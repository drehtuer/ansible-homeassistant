"""Error-level journal entries since the agent started.

``ErrorLog`` counts and keeps the most recent entries; it is pure and
tested with entry dicts. ``JournalWatcher`` follows the journal with
python3-systemd, imported only when it starts, so the rest of the agent
(and its tests) do not need it. The audio user reads the whole journal,
system and user units alike, through the ``systemd-journal`` group.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

log = logging.getLogger(__name__)

# Long messages (tracebacks) are cut so the attributes stay small.
MAX_MESSAGE = 300


@dataclass(frozen=True)
class JournalError:
    time: str
    unit: str
    message: str

    def as_json(self) -> dict[str, str]:
        return {"time": self.time, "unit": self.unit, "msg": self.message}


def _text(value: Any) -> str:
    # The journal keeps non-UTF-8 messages as bytes.
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    return "" if value is None else str(value)


def _time(value: Any) -> str:
    if isinstance(value, datetime):
        # python-systemd returns naive local time; make it explicit.
        moment = value if value.tzinfo else value.astimezone()
    elif isinstance(value, int | float):
        # Raw __REALTIME_TIMESTAMP: microseconds since the epoch.
        moment = datetime.fromtimestamp(value / 1_000_000, UTC)
    else:
        moment = datetime.now(UTC)
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def _unit(fields: Mapping[str, Any]) -> str:
    """The most useful name for where the entry came from.

    A user service's entries carry the user manager as _SYSTEMD_UNIT, so
    the user unit wins; a login session's scope says nothing, so the
    syslog identifier wins over it (``logger`` sets it to the user name).
    """
    user_unit = _text(fields.get("_SYSTEMD_USER_UNIT"))
    if user_unit:
        return user_unit
    unit = _text(fields.get("_SYSTEMD_UNIT"))
    if unit and not unit.endswith(".scope"):
        return unit
    for key in ("SYSLOG_IDENTIFIER", "_COMM"):
        value = _text(fields.get(key))
        if value:
            return value
    return unit or "unknown"


def entry_from_fields(fields: Mapping[str, Any]) -> JournalError:
    """A JournalError from one journal entry's fields."""
    message = _text(fields.get("MESSAGE")).strip()
    if len(message) > MAX_MESSAGE:
        message = message[: MAX_MESSAGE - 1] + "…"
    return JournalError(
        time=_time(fields.get("__REALTIME_TIMESTAMP")),
        unit=_unit(fields),
        message=message,
    )


class ErrorLog:
    """The count of error entries and the most recent ``recent`` of them."""

    def __init__(self, recent: int) -> None:
        self.count = 0
        self._recent: deque[JournalError] = deque(maxlen=recent)

    def add(self, entry: JournalError) -> None:
        self.count += 1
        self._recent.append(entry)

    def as_json(self) -> dict[str, Any]:
        """The ``state/errors`` document, newest entry first."""
        return {
            "count": self.count,
            "recent": [e.as_json() for e in reversed(self._recent)],
        }


class JournalWatcher:
    """Calls ``on_entry`` for every new entry of priority err or worse."""

    def __init__(self, on_entry: Callable[[Mapping[str, Any]], None]) -> None:
        self._on_entry = on_entry
        self._reader: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        from systemd import journal  # python3-systemd, on the Pi only

        reader = journal.Reader()
        reader.log_level(journal.LOG_ERR)
        # Only entries from now on: "since the agent started" (spec).
        reader.seek_tail()
        reader.get_previous()
        self._reader = reader
        self._journal = journal
        self._loop = loop
        loop.add_reader(reader.fileno(), self._readable)

    def stop(self) -> None:
        if self._reader is not None and self._loop is not None:
            self._loop.remove_reader(self._reader.fileno())
            self._reader.close()
            self._reader = None

    def _readable(self) -> None:
        # process() acknowledges the wake-up; APPEND means new entries and
        # INVALIDATE that files were rotated or added, which can also
        # bring new entries.
        if self._reader.process() == self._journal.NOP:
            return
        for fields in self._reader:
            self._on_entry(fields)
