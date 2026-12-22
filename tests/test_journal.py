"""Counting and keeping error-level journal entries."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from pi_agent.journal import (
    MAX_MESSAGE,
    ErrorLog,
    JournalError,
    entry_from_fields,
)

WHEN = datetime(2026, 12, 22, 6, 30, 5, tzinfo=UTC)


def test_system_unit() -> None:
    entry = entry_from_fields(
        {
            "__REALTIME_TIMESTAMP": WHEN,
            "_SYSTEMD_UNIT": "bluetooth.service",
            "SYSLOG_IDENTIFIER": "bluetoothd",
            "MESSAGE": "src/adapter.c: Failed to set mode",
            "PRIORITY": 3,
        }
    )
    assert entry == JournalError(
        "2026-12-22T06:30:05+00:00",
        "bluetooth.service",
        "src/adapter.c: Failed to set mode",
    )


def test_user_unit_wins_over_the_user_manager() -> None:
    entry = entry_from_fields(
        {
            "__REALTIME_TIMESTAMP": WHEN,
            "_SYSTEMD_UNIT": "user@999.service",
            "_SYSTEMD_USER_UNIT": "mpd.service",
            "MESSAGE": "output: Failed to open",
        }
    )
    assert entry.unit == "mpd.service"


def test_logger_in_a_login_session() -> None:
    # `logger -p err test` over SSH: the scope says nothing useful.
    entry = entry_from_fields(
        {
            "__REALTIME_TIMESTAMP": WHEN,
            "_SYSTEMD_UNIT": "session-4.scope",
            "SYSLOG_IDENTIFIER": "drehtuer",
            "MESSAGE": "test",
        }
    )
    assert entry.unit == "drehtuer"
    assert entry.message == "test"


def test_kernel_message() -> None:
    entry = entry_from_fields(
        {
            "__REALTIME_TIMESTAMP": WHEN,
            "_TRANSPORT": "kernel",
            "SYSLOG_IDENTIFIER": "kernel",
            "MESSAGE": "Under-voltage detected! (0x00050005)",
        }
    )
    assert entry.unit == "kernel"


def test_scope_without_identifier_and_nothing_at_all() -> None:
    assert entry_from_fields({"_SYSTEMD_UNIT": "session-1.scope"}).unit == (
        "session-1.scope"
    )
    assert entry_from_fields({}).unit == "unknown"


def test_binary_message_and_truncation() -> None:
    entry = entry_from_fields({"MESSAGE": b"bad \xff byte"})
    assert entry.message == "bad \ufffd byte"
    long = entry_from_fields({"MESSAGE": "x" * 1000})
    assert len(long.message) == MAX_MESSAGE
    assert long.message.endswith("…")


def test_timestamps() -> None:
    # python-systemd: naive local time.
    naive = datetime(2026, 12, 22, 7, 30, 5)
    expected = naive.astimezone().astimezone(UTC).isoformat(timespec="seconds")
    assert entry_from_fields({"__REALTIME_TIMESTAMP": naive}).time == expected
    # Another zone is converted to UTC.
    cet = datetime(2026, 12, 22, 7, 30, 5, tzinfo=timezone(timedelta(hours=1)))
    assert entry_from_fields({"__REALTIME_TIMESTAMP": cet}).time == (
        "2026-12-22T06:30:05+00:00"
    )
    # Raw microseconds.
    micros = int(WHEN.timestamp() * 1_000_000)
    assert entry_from_fields({"__REALTIME_TIMESTAMP": micros}).time == (
        "2026-12-22T06:30:05+00:00"
    )


def test_error_log_counts_and_keeps_the_newest() -> None:
    log = ErrorLog(recent=3)
    assert log.as_json() == {"count": 0, "recent": []}
    for i in range(5):
        log.add(JournalError(f"t{i}", "u", f"m{i}"))
    doc = log.as_json()
    assert doc["count"] == 5
    assert [e["msg"] for e in doc["recent"]] == ["m4", "m3", "m2"]
    assert doc["recent"][0] == {"time": "t4", "unit": "u", "msg": "m4"}


class FakeReader:
    """The parts of systemd.journal.Reader the watcher uses."""

    def __init__(self) -> None:
        self.calls: list[object] = []
        self.pending: list[dict] = []
        self.wakeup = 1  # APPEND

    def log_level(self, level: int) -> None:
        self.calls.append(("log_level", level))

    def seek_tail(self) -> None:
        self.calls.append("seek_tail")

    def get_previous(self) -> None:
        self.calls.append("get_previous")

    def fileno(self) -> int:
        return 42

    def process(self) -> int:
        return self.wakeup

    def __iter__(self):
        entries, self.pending = self.pending, []
        return iter(entries)

    def close(self) -> None:
        self.calls.append("close")


class FakeLoop:
    def __init__(self) -> None:
        self.readers: dict[int, object] = {}

    def add_reader(self, fd: int, callback: object) -> None:
        self.readers[fd] = callback

    def remove_reader(self, fd: int) -> None:
        del self.readers[fd]


def test_watcher_follows_only_new_error_entries(monkeypatch) -> None:
    import sys
    import types

    from pi_agent.journal import JournalWatcher

    reader = FakeReader()
    journal = types.SimpleNamespace(
        Reader=lambda: reader, LOG_ERR=3, NOP=0, APPEND=1, INVALIDATE=2
    )
    package = types.ModuleType("systemd")
    package.journal = journal  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "systemd", package)
    monkeypatch.setitem(sys.modules, "systemd.journal", journal)

    seen: list[dict] = []
    loop = FakeLoop()
    watcher = JournalWatcher(seen.append)
    watcher.start(loop)  # type: ignore[arg-type]
    # Priority err and worse, from the end of the journal.
    assert reader.calls == [("log_level", 3), "seek_tail", "get_previous"]
    assert 42 in loop.readers

    reader.pending = [{"MESSAGE": "a"}, {"MESSAGE": "b"}]
    loop.readers[42]()  # type: ignore[operator]
    assert [e["MESSAGE"] for e in seen] == ["a", "b"]

    # A wake-up without news reads nothing.
    reader.wakeup = 0
    reader.pending = [{"MESSAGE": "c"}]
    loop.readers[42]()  # type: ignore[operator]
    assert len(seen) == 2

    watcher.stop()
    assert loop.readers == {}
    assert reader.calls[-1] == "close"
