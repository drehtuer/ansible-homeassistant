"""Shared fakes for the host agent's tests.

The agent's I/O is injected, so these stand in for the event loop's
timer, BlueZ, MQTT and the readers; nothing here needs D-Bus, a broker
or the Pi.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

DATA = Path(__file__).parent / "data"


def load_json(name: str) -> Any:
    return json.loads((DATA / name).read_text())


class FakeTimer:
    def __init__(self, when: float, callback: Callable[[], None]) -> None:
        self.when = when
        self.callback = callback
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


class FakeClock:
    """A Scheduler whose time moves only when the test says so."""

    def __init__(self) -> None:
        self.now = 0.0
        self.timers: list[FakeTimer] = []

    def call_later(
        self, delay: float, callback: Callable[[], None]
    ) -> FakeTimer:
        timer = FakeTimer(self.now + delay, callback)
        self.timers.append(timer)
        return timer

    def advance(self, seconds: float) -> None:
        self.now += seconds
        for timer in sorted(self.timers, key=lambda t: t.when):
            if timer.when <= self.now and not timer.cancelled:
                timer.cancelled = True
                timer.callback()

    @property
    def pending(self) -> list[FakeTimer]:
        return [t for t in self.timers if not t.cancelled]


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


class FakePublisher:
    """Records what the agent publishes."""

    def __init__(self) -> None:
        self.messages: list[tuple[str, str, bool]] = []

    def publish(self, topic: str, payload: str, retain: bool = True) -> None:
        self.messages.append((topic, payload, retain))

    def last(self, topic: str) -> str | None:
        for t, payload, _ in reversed(self.messages):
            if t == topic:
                return payload
        return None

    def topics(self) -> list[str]:
        return [t for t, _, _ in self.messages]


class FakeBluez:
    """BlueZ as the agent sees it: records calls, serves an object tree."""

    adapter_path = "/org/bluez/hci0"

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.objects: dict[str, dict[str, dict[str, Any]]] = {
            self.adapter_path: {
                "org.bluez.Adapter1": {
                    "Discoverable": False,
                    "Pairable": False,
                }
            }
        }
        self.fail: set[str] = set()

    def _record(self, *call: Any) -> None:
        self.calls.append(call)
        if call[0] in self.fail:
            raise OSError(f"{call[0]} failed")

    @property
    def adapter(self) -> dict[str, Any]:
        return self.objects[self.adapter_path]["org.bluez.Adapter1"]

    async def register_agent(self) -> None:
        self._record("register_agent")

    async def hide(self) -> None:
        self._record("hide")
        self.adapter.update(Discoverable=False, Pairable=False)

    async def show(self, seconds: int, restart: bool) -> None:
        self._record("show", seconds, restart)
        self.adapter.update(Discoverable=True, Pairable=True)

    async def adapter_properties(self) -> dict[str, Any]:
        self._record("adapter_properties")
        return dict(self.adapter)

    async def managed_objects(self) -> dict[str, dict[str, dict[str, Any]]]:
        self._record("managed_objects")
        return self.objects

    async def trust(self, device_path: str) -> None:
        self._record("trust", device_path)
        self.objects[device_path]["org.bluez.Device1"]["Trusted"] = True

    def add_device(self, address: str, name: str, **props: Any) -> str:
        path = f"{self.adapter_path}/dev_{address.replace(':', '_')}"
        self.objects[path] = {
            "org.bluez.Device1": {
                "Address": address,
                "Alias": name,
                "Paired": False,
                "Trusted": False,
                "Connected": False,
                **props,
            }
        }
        return path

    def names(self) -> list[str]:
        return [c[0] for c in self.calls]
