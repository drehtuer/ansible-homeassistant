"""The Pi's health: temperature, throttling, memory, disk, Wi-Fi, uptime.

Everything comes from /proc and /sys except the firmware's throttling
flags, which ``vcgencmd get_throttled`` reports (package raspi-utils-core
on Ubuntu 26.04; it opens /dev/vcio, which the host_agent role gives to
the ``video`` group). Some Raspberry Pi kernels also expose the value in
sysfs, which is the fallback; Ubuntu 26.04's does not. Each reading that fails is ``null`` in the document instead of
failing the others.

The parsers are pure functions; ``HealthReader`` takes its paths and
commands as arguments so the tests run them on fixture files.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

# Bits of the firmware's get_throttled value (Raspberry Pi documentation,
# "vcgencmd"): the low bits are the current state, the same bits shifted
# by 16 are "has occurred since boot".
UNDERVOLTAGE = 1 << 0
FREQ_CAPPED = 1 << 1
THROTTLED = 1 << 2
SOFT_TEMP_LIMIT = 1 << 3
OCCURRED_SHIFT = 16
# Any of these means the CPU is not running at full speed.
_SLOWED = FREQ_CAPPED | THROTTLED | SOFT_TEMP_LIMIT


@dataclass(frozen=True)
class Throttling:
    """The decoded get_throttled value."""

    raw: int

    def _now(self, mask: int) -> bool:
        return bool(self.raw & mask)

    def _occurred(self, mask: int) -> bool:
        return bool(self.raw & (mask << OCCURRED_SHIFT))

    @property
    def undervoltage(self) -> bool:
        return self._now(UNDERVOLTAGE)

    @property
    def undervoltage_occurred(self) -> bool:
        return self._occurred(UNDERVOLTAGE)

    @property
    def throttled(self) -> bool:
        """Frequency capped, throttled or at the soft temperature limit."""
        return self._now(_SLOWED)

    @property
    def throttled_occurred(self) -> bool:
        return self._occurred(_SLOWED)

    def as_json(self) -> dict[str, Any]:
        return {
            "undervoltage": self.undervoltage,
            "undervoltage_occurred": self.undervoltage_occurred,
            "throttled": self.throttled,
            "throttled_occurred": self.throttled_occurred,
            "throttled_raw": f"0x{self.raw:x}",
        }


UNKNOWN_THROTTLING: dict[str, Any] = {
    "undervoltage": None,
    "undervoltage_occurred": None,
    "throttled": None,
    "throttled_occurred": None,
    "throttled_raw": None,
}

_THROTTLED_OUTPUT = re.compile(r"^\s*(?:throttled=)?(?:0x)?([0-9a-fA-F]+)\s*$")


def parse_throttled(text: str) -> int:
    """``throttled=0x50005`` (vcgencmd) or ``50005`` (sysfs) as an int."""
    match = _THROTTLED_OUTPUT.match(text)
    if match is None:
        raise ValueError(f"unexpected get_throttled output: {text!r}")
    return int(match.group(1), 16)


def parse_cpu_temp(text: str) -> float:
    """thermal_zone0/temp is in millidegrees Celsius."""
    return round(int(text.strip()) / 1000, 1)


def parse_meminfo(text: str) -> float:
    """Percent of memory in use, as ``free`` counts it (not available)."""
    values: dict[str, int] = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        fields = rest.split()
        if fields:
            values[key] = int(fields[0])
    total, available = values["MemTotal"], values["MemAvailable"]
    return round(100 * (total - available) / total, 1)


def disk_used_percent(stat: os.statvfs_result) -> float:
    """Percent of the file system in use, the way ``df`` computes it.

    Blocks reserved for root count neither as used nor as available.
    """
    used = stat.f_blocks - stat.f_bfree
    usable = used + stat.f_bavail
    return round(100 * used / usable, 1) if usable else 0.0


def parse_wireless(text: str, interface: str) -> float | None:
    """The signal level in dBm from /proc/net/wireless."""
    for line in text.splitlines():
        name, sep, rest = line.partition(":")
        if not sep or name.strip() != interface:
            continue
        # status, link quality, level, noise, ...
        fields = rest.split()
        if len(fields) >= 3:
            return float(fields[2].rstrip("."))
    return None


_IW_SIGNAL = re.compile(r"^\s*signal:\s*(-?\d+(?:\.\d+)?)\s*dBm", re.MULTILINE)


def parse_iw_link(text: str) -> float | None:
    """The signal level from ``iw dev <interface> link``."""
    match = _IW_SIGNAL.search(text)
    return float(match.group(1)) if match else None


def parse_btime(stat_text: str) -> datetime:
    """The boot time from /proc/stat's ``btime`` line.

    Not now minus /proc/uptime: that moves by a fraction of a second
    between readings, and a timestamp sensor would change with it.
    """
    for line in stat_text.splitlines():
        key, _, value = line.partition(" ")
        if key == "btime":
            return datetime.fromtimestamp(int(value), UTC)
    raise ValueError("no btime in /proc/stat")


async def run_command(args: Sequence[str], timeout: float = 5.0) -> str | None:
    """A command's standard output, or None if it failed or hung."""
    try:
        process = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError as error:
        log.debug("Cannot run %s: %s", args[0], error)
        return None
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout)
    except TimeoutError:
        process.kill()
        await process.wait()
        log.debug("%s timed out", args[0])
        return None
    if process.returncode != 0:
        log.debug("%s exited with %s", args[0], process.returncode)
        return None
    return stdout.decode(errors="replace")


@dataclass
class HealthReader:
    """Reads one health document; paths are overridable for the tests."""

    wifi_interface: str = "wlan0"
    root: str = "/"
    thermal: Path = Path("/sys/class/thermal/thermal_zone0/temp")
    meminfo: Path = Path("/proc/meminfo")
    stat: Path = Path("/proc/stat")
    wireless: Path = Path("/proc/net/wireless")
    throttled_sysfs: Path = Path(
        "/sys/devices/platform/soc/soc:firmware/get_throttled"
    )
    vcgencmd: Sequence[str] = ("vcgencmd", "get_throttled")
    iw: Sequence[str] = ("iw", "dev", "{interface}", "link")
    statvfs: Callable[[str], os.statvfs_result] = os.statvfs
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    def _read(self, path: Path) -> str | None:
        try:
            return path.read_text()
        except OSError as error:
            log.debug("Cannot read %s: %s", path, error)
            return None

    async def throttling(self) -> Throttling | None:
        output = await run_command(self.vcgencmd)
        if output is None:
            output = self._read(self.throttled_sysfs)
        if output is None:
            return None
        try:
            return Throttling(parse_throttled(output))
        except ValueError as error:
            log.warning("%s", error)
            return None

    async def wifi_signal(self) -> float | None:
        text = self._read(self.wireless)
        signal = parse_wireless(text, self.wifi_interface) if text else None
        if signal is None:
            args = [a.format(interface=self.wifi_interface) for a in self.iw]
            output = await run_command(args)
            signal = parse_iw_link(output) if output else None
        return signal

    async def read(self) -> dict[str, Any]:
        """The ``state/health`` document."""
        doc: dict[str, Any] = {}

        text = self._read(self.thermal)
        doc["cpu_temp"] = _guarded(parse_cpu_temp, text)

        throttling = await self.throttling()
        doc.update(throttling.as_json() if throttling else UNKNOWN_THROTTLING)

        doc["memory_used"] = _guarded(parse_meminfo, self._read(self.meminfo))
        try:
            doc["disk_used"] = disk_used_percent(self.statvfs(self.root))
        except OSError as error:
            log.debug("Cannot stat %s: %s", self.root, error)
            doc["disk_used"] = None
        doc["wifi_signal"] = await self.wifi_signal()

        boot = _guarded(parse_btime, self._read(self.stat))
        now = self.clock()
        doc["boot_time"] = boot.isoformat() if boot else None
        doc["uptime"] = int((now - boot).total_seconds()) if boot else None
        return doc


def _guarded[T](parse: Callable[[str], T], text: str | None) -> T | None:
    """``parse(text)``, or None if there is no text or it does not parse."""
    if text is None:
        return None
    try:
        return parse(text)
    except (ValueError, KeyError, IndexError, ZeroDivisionError) as error:
        log.warning("Unexpected health data: %s", error)
        return None
