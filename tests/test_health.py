"""Health readings, above all the firmware's throttling bits."""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pi_agent.health import (
    HealthReader,
    Throttling,
    disk_used_percent,
    parse_btime,
    parse_cpu_temp,
    parse_iw_link,
    parse_meminfo,
    parse_throttled,
    parse_wireless,
)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("throttled=0x0\n", 0),
        ("throttled=0x50005\n", 0x50005),
        ("throttled=0xE0008", 0xE0008),
        # sysfs prints the bare hex value.
        ("50000\n", 0x50000),
    ],
)
def test_parse_throttled(text: str, value: int) -> None:
    assert parse_throttled(text) == value


@pytest.mark.parametrize("text", ["", 'error=1 error_msg="x"', "0xZZ"])
def test_parse_throttled_rejects_garbage(text: str) -> None:
    with pytest.raises(ValueError):
        parse_throttled(text)


@pytest.mark.parametrize(
    ("raw", "now_uv", "past_uv", "now_thr", "past_thr"),
    [
        (0x0, False, False, False, False),
        # Under-voltage now (bit 0) and since boot (bit 16).
        (0x10001, True, True, False, False),
        # Under-voltage since boot only: the classic weak power supply.
        (0x50000, False, True, False, True),
        # Throttled now and since boot (bits 2 and 18), and the usual
        # "everything" value with under-voltage.
        (0x50005, True, True, True, True),
        # Frequency capped (bit 1) counts as throttled.
        (0x20002, False, False, True, True),
        # Soft temperature limit (bit 3, 19).
        (0x80008, False, False, True, True),
        (0x80000, False, False, False, True),
    ],
)
def test_throttling_bits(
    raw: int, now_uv: bool, past_uv: bool, now_thr: bool, past_thr: bool
) -> None:
    flags = Throttling(raw)
    assert flags.undervoltage is now_uv
    assert flags.undervoltage_occurred is past_uv
    assert flags.throttled is now_thr
    assert flags.throttled_occurred is past_thr


def test_throttling_document() -> None:
    assert Throttling(0x50005).as_json() == {
        "undervoltage": True,
        "undervoltage_occurred": True,
        "throttled": True,
        "throttled_occurred": True,
        "throttled_raw": "0x50005",
    }


def test_cpu_temp() -> None:
    assert parse_cpu_temp("48234\n") == 48.2


MEMINFO = """\
MemTotal:        1891744 kB
MemFree:          212340 kB
MemAvailable:    1135046 kB
Buffers:           61200 kB
"""


def test_meminfo() -> None:
    assert parse_meminfo(MEMINFO) == 40.0


def test_disk_used() -> None:
    stat = os.statvfs_result((4096, 4096, 1000, 400, 350, 0, 0, 0, 0, 255))
    # 600 used, 350 available to users, 50 reserved for root.
    assert disk_used_percent(stat) == round(100 * 600 / 950, 1)


# The two header lines as the kernel prints them, shortened.
WIRELESS = """\
Inter-| sta-|   Quality        |   Discarded packets    | Missed | WE
 face | tus | link level noise |  nwid  crypt   frag    | beacon | 22
 wlan0: 0000   54.  -56.  -256        0      0      0      0     39        0
"""


def test_wireless() -> None:
    assert parse_wireless(WIRELESS, "wlan0") == -56.0
    assert parse_wireless(WIRELESS, "wlan1") is None


def test_iw_link() -> None:
    text = (
        "Connected to 00:11:22:33:44:55 (on wlan0)\n"
        "\tSSID: home\n\tfreq: 5180\n\tsignal: -61 dBm\n"
    )
    assert parse_iw_link(text) == -61.0
    assert parse_iw_link("Not connected.\n") is None


def test_btime() -> None:
    stat = "cpu  1 2 3\nbtime 1766383200\nprocesses 1234\n"
    assert parse_btime(stat) == datetime(2025, 12, 22, 6, 0, tzinfo=UTC)
    with pytest.raises(ValueError):
        parse_btime("cpu 1 2 3\n")


def fake_command(
    tmp_path: Path, name: str, output: str, rc: int = 0
) -> list[str]:
    """A command that prints ``output``, for the reader's subprocesses."""
    script = tmp_path / name
    script.write_text(
        f"import sys\nsys.stdout.write({output!r})\nsys.exit({rc})\n"
    )
    return [sys.executable, str(script)]


def make_reader(tmp_path: Path, **overrides: object) -> HealthReader:
    (tmp_path / "temp").write_text("51234\n")
    (tmp_path / "meminfo").write_text(MEMINFO)
    (tmp_path / "stat").write_text("btime 1766383200\n")
    (tmp_path / "wireless").write_text(WIRELESS)
    options: dict[str, object] = {
        "thermal": tmp_path / "temp",
        "meminfo": tmp_path / "meminfo",
        "stat": tmp_path / "stat",
        "wireless": tmp_path / "wireless",
        "throttled_sysfs": tmp_path / "missing",
        "vcgencmd": fake_command(tmp_path, "vcgencmd", "throttled=0x50000\n"),
        "iw": fake_command(tmp_path, "iw", "", rc=1),
        "statvfs": lambda path: os.statvfs_result(
            (4096, 4096, 1000, 500, 500, 0, 0, 0, 0, 255)
        ),
        "clock": lambda: datetime(2025, 12, 22, 7, 0, tzinfo=UTC),
    }
    options.update(overrides)
    return HealthReader(**options)  # type: ignore[arg-type]


def test_reader(tmp_path: Path) -> None:
    doc = asyncio.run(make_reader(tmp_path).read())
    assert doc == {
        "cpu_temp": 51.2,
        "undervoltage": False,
        "undervoltage_occurred": True,
        "throttled": False,
        "throttled_occurred": True,
        "throttled_raw": "0x50000",
        "memory_used": 40.0,
        "disk_used": 50.0,
        "wifi_signal": -56.0,
        "boot_time": "2025-12-22T06:00:00+00:00",
        "uptime": 3600,
    }


def test_reader_falls_back_to_sysfs_and_iw(tmp_path: Path) -> None:
    (tmp_path / "get_throttled").write_text("50005\n")
    (tmp_path / "no-wlan").write_text(WIRELESS.replace("wlan0", "wlan9"))
    reader = make_reader(
        tmp_path,
        vcgencmd=["/nonexistent/vcgencmd", "get_throttled"],
        throttled_sysfs=tmp_path / "get_throttled",
        wireless=tmp_path / "no-wlan",
        iw=fake_command(tmp_path, "iw-ok", "\tsignal: -70 dBm\n"),
    )
    doc = asyncio.run(reader.read())
    assert doc["throttled_raw"] == "0x50005"
    assert doc["undervoltage"] is True
    assert doc["wifi_signal"] == -70.0


def test_reader_reports_unknown_values(tmp_path: Path) -> None:
    def no_disk(path: str) -> os.statvfs_result:
        raise OSError("gone")

    reader = make_reader(
        tmp_path,
        thermal=tmp_path / "missing",
        meminfo=tmp_path / "missing",
        stat=tmp_path / "missing",
        wireless=tmp_path / "missing",
        vcgencmd=fake_command(tmp_path, "vc-fail", "", rc=255),
        statvfs=no_disk,
    )
    doc = asyncio.run(reader.read())
    assert set(doc.values()) == {None}
    assert len(doc) == 11


def test_reader_survives_bad_data(tmp_path: Path) -> None:
    (tmp_path / "bad").write_text("garbage\n")
    reader = make_reader(
        tmp_path,
        thermal=tmp_path / "bad",
        meminfo=tmp_path / "bad",
        vcgencmd=fake_command(tmp_path, "vc-odd", "error=2\n"),
    )
    doc = asyncio.run(reader.read())
    assert doc["cpu_temp"] is None
    assert doc["memory_used"] is None
    assert doc["throttled_raw"] is None
    assert doc["disk_used"] == 50.0
