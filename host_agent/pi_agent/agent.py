"""The agent: ties the window, BlueZ, the sources and MQTT together.

Everything runs in one asyncio loop. The collaborators are passed in
(``__main__`` builds the real ones), so the tests drive the agent with
fakes and no D-Bus, broker or Pi.

Adapter changes (show, hide, register) go through one queue and run one
after another, in the order the window asked for them: an open followed
at once by a close must leave the adapter hidden, never the other way
round.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Protocol

from .audio import AudioState, MpdStatus, Stream, active_audio
from .bluetooth import BluetoothState, Event, parse_objects
from .config import Config
from .discovery import messages
from .journal import ErrorLog, entry_from_fields
from .pairing import PairingGate, PairingWindow, Scheduler, WindowEvent
from .topics import Topics

log = logging.getLogger(__name__)

# Signals arrive in bursts (a phone connecting changes a dozen
# properties); wait this long after the first before refreshing.
SETTLE = 0.3
# Journal errors can come in bursts too; publish at most this often.
ERRORS_DELAY = 1.0


class BluezApi(Protocol):
    """What the agent needs from ``bluez.Bluez``."""

    adapter_path: str

    async def register_agent(self) -> None: ...
    async def hide(self) -> None: ...
    async def show(self, seconds: int, restart: bool) -> None: ...
    async def adapter_properties(self) -> dict[str, Any]: ...
    async def managed_objects(
        self,
    ) -> dict[str, dict[str, dict[str, Any]]]: ...
    async def trust(self, device_path: str) -> None: ...


class Publisher(Protocol):
    """What the agent needs from ``mqtt.MqttLink``."""

    def publish(
        self, topic: str, payload: str, retain: bool = True
    ) -> None: ...


# What a failed D-Bus call raises: dbus_next.DBusError is an Exception,
# a lost connection an OSError or EOFError. Kept broad on purpose: a
# BlueZ hiccup must not stop the agent.
BluezError = Exception

AdapterOp = Callable[[], Awaitable[None]]

# D-Bus errors that mean "bluetoothd or the adapter is not there".
_ABSENT = {
    "org.freedesktop.DBus.Error.ServiceUnknown",
    "org.freedesktop.DBus.Error.NoReply",
    "org.freedesktop.DBus.Error.UnknownObject",
    "org.bluez.Error.NotReady",
}


class Agent:
    def __init__(
        self,
        config: Config,
        *,
        loop: asyncio.AbstractEventLoop,
        bluez: BluezApi,
        read_streams: Callable[[], Awaitable[list[Stream] | None]],
        read_mpd: Callable[[], Awaitable[MpdStatus | None]],
        read_health: Callable[[], Awaitable[dict[str, Any]]],
        model: str = "",
        scheduler: Scheduler | None = None,
    ) -> None:
        self.config = config
        self.topics = Topics(config.prefix, config.discovery_prefix)
        self._loop = loop
        self._bluez = bluez
        self._read_streams = read_streams
        self._read_mpd = read_mpd
        self._read_health = read_health
        self._model = model
        # The window's timer runs on the loop; the tests pass a fake clock.
        self.window = PairingWindow(
            config.pairing_window, scheduler or loop, self._window_event
        )
        self.gate = PairingGate(self.window)
        self.errors = ErrorLog(config.recent_errors)
        self.bluetooth = BluetoothState()
        self.audio = AudioState()
        self._mqtt: Publisher | None = None
        # The last payload of every state topic, republished on connect.
        self._last: dict[str, str] = {}
        self._ops: asyncio.Queue[AdapterOp] = asyncio.Queue()
        self._wake = asyncio.Event()
        self._errors_timer: asyncio.TimerHandle | None = None

    # --- MQTT --------------------------------------------------------

    def attach(self, mqtt: Publisher) -> None:
        self._mqtt = mqtt

    def _send(self, topic: str, payload: str) -> None:
        if self._mqtt is not None:
            self._mqtt.publish(topic, payload, retain=True)

    def _publish(self, topic: str, payload: str) -> None:
        """Publish a state if it changed; remember it for reconnects."""
        if self._last.get(topic) == payload:
            return
        self._last[topic] = payload
        self._send(topic, payload)

    def _publish_json(self, topic: str, doc: Mapping[str, Any]) -> None:
        self._publish(
            topic, json.dumps(doc, sort_keys=True, ensure_ascii=False)
        )

    def publish_discovery(self) -> None:
        for topic, payload in messages(
            self.topics, self.config.hostname, self._model
        ):
            self._send(topic, payload)

    def on_mqtt_connected(self) -> None:
        """Discovery, then every known state, then ``online``.

        In that order so that Home Assistant has values to show the
        moment the entities become available.
        """
        self.publish_discovery()
        for topic, payload in self._last.items():
            self._send(topic, payload)
        self._send(self.topics.availability, "online")

    def on_mqtt_message(
        self, topic: str, payload: bytes, retained: bool
    ) -> None:
        if topic == self.topics.cmd_pairing:
            # A retained command would open the window at every
            # reconnect; Home Assistant's button never retains.
            if retained:
                log.warning("Ignoring a retained message on %s", topic)
                return
            self.window.open()
        elif topic == self.topics.ha_status and payload.strip() == b"online":
            # Home Assistant (re)started: it asks for discovery again.
            log.info("Home Assistant is online; republishing discovery")
            self.on_mqtt_connected()

    # --- Pairing window and adapter ----------------------------------

    def _enqueue(self, op: AdapterOp) -> None:
        self._ops.put_nowait(op)

    async def _adapter_worker(self) -> None:
        while True:
            op = await self._ops.get()
            try:
                await op()
            except BluezError as error:
                # BlueZ not (yet) running is expected at boot and while
                # it restarts; the APPEARED event repeats the work. A
                # warning keeps it out of the journal error count.
                kind = getattr(error, "type", "")
                level = logging.WARNING if kind in _ABSENT else logging.ERROR
                log.log(level, "BlueZ call failed: %s %s", kind, error)
            finally:
                self._ops.task_done()

    def _window_event(self, event: WindowEvent) -> None:
        if event is WindowEvent.CLOSED:
            self._enqueue(self._bluez.hide)
            self._publish(self.topics.state_pairing, "OFF")
            return
        restart = event is WindowEvent.EXTENDED
        self._enqueue(lambda: self._show(restart))
        self._publish(self.topics.state_pairing, "ON")

    async def _show(self, restart: bool) -> None:
        try:
            await self._bluez.show(self.config.pairing_window, restart)
        except BluezError:
            # The adapter could not be opened: say so instead of showing
            # a window that phones cannot use.
            self.window.close()
            raise

    async def _bluez_appeared(self) -> None:
        """bluetoothd (re)started: it forgot the agent and the window.

        Hidden first: if registering fails, the adapter is still closed.
        Hidden again after: registering an agent with an IO capability
        makes BlueZ switch the adapter to bondable, which is its Pairable
        property (adapter_set_io_capability; seen on the Pi with BlueZ
        5.85: Pairable went true at every agent start).

        Right after bluetoothd starts, the adapter is not there or not
        powered yet and hiding fails; registering needs only bluetoothd,
        so it goes ahead, and the adapter's Powered signal brings the
        agent back here to hide it (seen on the Pi after `systemctl
        restart bluetooth`: the agent stayed unregistered before).
        """
        await self._hide_quietly()
        await self._bluez.register_agent()
        await self._hide_quietly()

    async def _hide_quietly(self) -> None:
        """Hide the adapter; one that is not ready yet is a warning."""
        try:
            await self._bluez.hide()
        except BluezError as error:
            kind = getattr(error, "type", "")
            log.warning("Adapter not ready to hide yet: %s %s", kind, error)

    async def _check_adapter(self) -> None:
        """End the window if the adapter has closed by itself."""
        if not self.window.is_open:
            return
        props = await self._bluez.adapter_properties()
        if not (props.get("Discoverable") and props.get("Pairable")):
            log.info("The adapter closed the pairing window itself")
            self.window.close()

    def on_bluez_event(self, event: Event) -> None:
        if event is Event.APPEARED:
            log.info("BlueZ or the adapter appeared")
            # Spec: a window never survives a restart of Bluetooth.
            self.window.close()
            self._enqueue(self._bluez_appeared)
        elif event is Event.GONE:
            log.warning("BlueZ or the adapter went away")
            self.window.close()
        elif event is Event.ADAPTER_CLOSED:
            # Checked in the queue, after any show still in progress: an
            # extended window hides the adapter for a moment on purpose.
            self._enqueue(self._check_adapter)
        self._wake.set()

    def is_paired(self, device_path: str) -> bool:
        return any(
            d.path == device_path and d.paired for d in self.bluetooth.devices
        )

    # --- Status ------------------------------------------------------

    async def refresh_bluetooth(self) -> None:
        try:
            objects = await self._bluez.managed_objects()
        except BluezError as error:
            log.debug("Cannot read BlueZ's devices: %s", error)
            return
        state = parse_objects(objects, self._bluez.adapter_path)
        for device in state.devices:
            if self.gate.should_trust(
                device.path, device.paired, device.trusted
            ):
                try:
                    await self._bluez.trust(device.path)
                except BluezError as error:
                    log.error("Cannot trust %s: %s", device.address, error)
        self.bluetooth = state
        self._publish_json(self.topics.state_bluetooth, state.as_json())

    async def refresh_audio(self) -> None:
        streams = await self._read_streams()
        mpd = await self._read_mpd()
        self.audio = active_audio(streams, mpd, self.bluetooth)
        self._publish_json(self.topics.state_audio, self.audio.as_json())

    async def refresh_health(self) -> None:
        self._publish_json(self.topics.state_health, await self._read_health())

    def on_journal_entry(self, fields: Mapping[str, Any]) -> None:
        entry = entry_from_fields(fields)
        log.debug("Journal error from %s", entry.unit)
        self.errors.add(entry)
        if self._errors_timer is None:
            self._errors_timer = self._loop.call_later(
                ERRORS_DELAY, self._publish_errors
            )

    def _publish_errors(self) -> None:
        self._errors_timer = None
        self._publish_json(self.topics.state_errors, self.errors.as_json())

    async def _status_loop(self) -> None:
        while True:
            try:
                await self.refresh_bluetooth()
                await self.refresh_audio()
            except Exception:
                # A bug in one reading must not end the status updates.
                log.exception("Status refresh failed")
            try:
                await asyncio.wait_for(
                    self._wake.wait(), self.config.status_interval
                )
                await asyncio.sleep(SETTLE)
            except TimeoutError:
                pass
            self._wake.clear()

    async def _health_loop(self) -> None:
        while True:
            try:
                await self.refresh_health()
            except Exception:
                log.exception("Health refresh failed")
            await asyncio.sleep(self.config.health_interval)

    # --- Lifetime ----------------------------------------------------

    async def run(self, stop: asyncio.Event) -> None:
        """Run until ``stop`` is set, then leave the adapter hidden."""
        self._publish(self.topics.state_pairing, "OFF")
        self._publish_errors()
        # Hidden from the start: the state after a crash mid-window.
        self._enqueue(self._bluez_appeared)
        tasks = [
            asyncio.create_task(self._adapter_worker(), name="adapter"),
            asyncio.create_task(self._status_loop(), name="status"),
            asyncio.create_task(self._health_loop(), name="health"),
        ]
        try:
            await stop.wait()
            log.info("Stopping")
            self.window.close()
            try:
                await asyncio.wait_for(self._ops.join(), 5)
            except TimeoutError:
                log.warning("BlueZ did not answer while stopping")
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if self._errors_timer is not None:
                self._errors_timer.cancel()
