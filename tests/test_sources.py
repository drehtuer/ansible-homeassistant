"""pw-dump and mpd readers, with a stand-in command and mpd client."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, ClassVar

from conftest import DATA
from pi_agent.audio import Kind, MpdStatus
from pi_agent.sources import MpdReader, read_pw_dump


def printer(tmp_path: Path, text: str, rc: int = 0) -> list[str]:
    script = tmp_path / "pw-dump"
    script.write_text(
        f"import sys\nsys.stdout.write({text!r})\nsys.exit({rc})\n"
    )
    return [sys.executable, str(script)]


def test_pw_dump(tmp_path: Path) -> None:
    text = (DATA / "pw-dump-bluetooth.json").read_text()
    streams = asyncio.run(read_pw_dump(printer(tmp_path, text)))
    assert streams is not None
    assert [s.kind for s in streams] == [Kind.BLUETOOTH, Kind.MPD]


def test_pw_dump_failures(tmp_path: Path) -> None:
    assert asyncio.run(read_pw_dump(["/nonexistent/pw-dump"])) is None
    assert asyncio.run(read_pw_dump(printer(tmp_path, "", rc=1))) is None
    assert asyncio.run(read_pw_dump(printer(tmp_path, "not json"))) is None
    assert asyncio.run(read_pw_dump(printer(tmp_path, json.dumps({})))) is None


def test_pw_dump_timeout(tmp_path: Path) -> None:
    script = tmp_path / "slow"
    script.write_text("import time\ntime.sleep(10)\n")
    command = [sys.executable, str(script)]
    assert asyncio.run(read_pw_dump(command, timeout=0.2)) is None


class FakeMpd:
    instances: ClassVar[list[FakeMpd]] = []

    def __init__(self, fail_connect: bool = False) -> None:
        self.fail_connect = fail_connect
        self.fail_status = False
        self.connected_to: tuple[str, int] | None = None
        self.disconnected = False
        FakeMpd.instances.append(self)

    async def connect(self, host: str, port: int) -> None:
        if self.fail_connect:
            raise ConnectionRefusedError("refused")
        self.connected_to = (host, port)

    async def status(self) -> dict[str, Any]:
        if self.fail_status:
            raise ConnectionResetError("reset")
        return {"state": "play"}

    async def currentsong(self) -> dict[str, Any]:
        return {"title": "T", "artist": "A", "file": "http://x/y"}

    def disconnect(self) -> None:
        self.disconnected = True


def test_mpd_reader_keeps_one_connection() -> None:
    FakeMpd.instances = []
    reader = MpdReader("127.0.0.1", 6600, client_factory=FakeMpd)

    async def scenario() -> None:
        first = await reader.read()
        second = await reader.read()
        assert first == second == MpdStatus("play", "T", "A", "", "http://x/y")

    asyncio.run(scenario())
    assert len(FakeMpd.instances) == 1
    assert FakeMpd.instances[0].connected_to == ("127.0.0.1", 6600)
    reader.close()
    assert FakeMpd.instances[0].disconnected


def test_mpd_reader_reconnects_after_a_failure() -> None:
    FakeMpd.instances = []
    reader = MpdReader("127.0.0.1", 6600, client_factory=FakeMpd)

    async def scenario() -> None:
        assert await reader.read() is not None
        FakeMpd.instances[0].fail_status = True
        assert await reader.read() is None
        assert FakeMpd.instances[0].disconnected
        assert await reader.read() is not None

    asyncio.run(scenario())
    assert len(FakeMpd.instances) == 2


def test_mpd_not_running() -> None:
    reader = MpdReader(
        "127.0.0.1", 6600, client_factory=lambda: FakeMpd(fail_connect=True)
    )
    assert asyncio.run(reader.read()) is None
