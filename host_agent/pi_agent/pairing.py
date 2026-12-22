"""The pairing window and the gate BlueZ's pairing requests pass.

Pure logic, no D-Bus: ``bluez.py`` turns window events into adapter
property changes and asks the gate before answering BlueZ. Pairing is
gated twice (design, "Bluetooth"): the adapter is pairable and
discoverable only while the window is open, and the agent rejects every
request that reaches it outside the window. Neither has to be perfect on
its own.
"""

from __future__ import annotations

import enum
import logging
from collections.abc import Callable
from typing import Protocol

log = logging.getLogger(__name__)


class Handle(Protocol):
    """What a scheduled callback returns: asyncio.TimerHandle has it."""

    def cancel(self) -> None: ...


class Scheduler(Protocol):
    """Runs a callback later; the asyncio event loop is one."""

    def call_later(
        self, delay: float, callback: Callable[[], None]
    ) -> Handle: ...


class WindowEvent(enum.Enum):
    """What happened to the window; the adapter follows each one."""

    OPENED = "opened"
    # Opened again while open: the full time starts over, so BlueZ's own
    # timeouts have to start over too.
    EXTENDED = "extended"
    CLOSED = "closed"


class PairingWindow:
    """A window that closes itself ``duration`` seconds after it opened.

    Opening it while it is open restarts the time (spec "Window opened
    again while open"). ``on_event`` is called synchronously for every
    change, from the event loop.
    """

    def __init__(
        self,
        duration: float,
        scheduler: Scheduler,
        on_event: Callable[[WindowEvent], None],
    ) -> None:
        self.duration = duration
        self._scheduler = scheduler
        self._on_event = on_event
        self._timer: Handle | None = None

    @property
    def is_open(self) -> bool:
        return self._timer is not None

    def open(self) -> None:
        """Open the window, or restart its time if it is open."""
        extended = self.is_open
        if self._timer is not None:
            self._timer.cancel()
        self._timer = self._scheduler.call_later(self.duration, self._expire)
        event = WindowEvent.EXTENDED if extended else WindowEvent.OPENED
        log.info("Pairing window %s for %g s", event.value, self.duration)
        self._on_event(event)

    def close(self) -> None:
        """Close the window now; nothing happens if it is closed."""
        if self._timer is None:
            return
        self._timer.cancel()
        self._timer = None
        log.info("Pairing window closed")
        self._on_event(WindowEvent.CLOSED)

    def _expire(self) -> None:
        # The timer has fired; cancelling it again in close() is harmless.
        self.close()


class PairingGate:
    """Decides BlueZ's agent requests and which devices to trust."""

    def __init__(self, window: PairingWindow) -> None:
        self._window = window
        # Devices whose pairing this agent allowed. Pairing may complete
        # a moment after the window closed; they are still trusted then.
        self._accepted: set[str] = set()

    def allow_pairing(self, device: str) -> bool:
        """A pairing request (PIN, passkey, confirmation, authorization)."""
        if self._window.is_open:
            self._accepted.add(device)
            log.info("Pairing request from %s accepted", device)
            return True
        log.warning("Pairing request from %s rejected: window closed", device)
        return False

    def allow_service(self, device: str, paired: bool) -> bool:
        """A connection to a profile from a device that is not trusted.

        A paired device may connect at any time (spec "Paired devices
        reconnect"); anything else only while the window is open.
        """
        allowed = paired or self._window.is_open
        if not allowed:
            log.warning("Service request from %s rejected", device)
        return allowed

    def should_trust(self, device: str, paired: bool, trusted: bool) -> bool:
        """Whether to mark ``device`` trusted now.

        A device is trusted once it is paired, if this agent accepted its
        request or the window is open: with "Just Works" pairing the
        kernel may accept without asking the agent at all, and only the
        adapter's Pairable property gated it.
        """
        if not paired or trusted:
            return False
        if device in self._accepted or self._window.is_open:
            self._accepted.discard(device)
            return True
        return False

    def forget(self, device: str) -> None:
        """The device was removed from BlueZ."""
        self._accepted.discard(device)
