"""The agent end to end, with fake BlueZ, MQTT, sources and clock."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from conftest import FakeBluez, FakeClock, FakePublisher
from pi_agent import agent as agent_module
from pi_agent.agent import Agent
from pi_agent.audio import Kind, MpdStatus, Stream
from pi_agent.bluetooth import Event
from pi_agent.config import Config

PREFIX = "pi-agent/pi"
PAIRING = f"{PREFIX}/state/pairing"
BLUETOOTH = f"{PREFIX}/state/bluetooth"
AUDIO = f"{PREFIX}/state/audio"
HEALTH = f"{PREFIX}/state/health"
ERRORS = f"{PREFIX}/state/errors"
AVAILABILITY = f"{PREFIX}/availability"
CMD = f"{PREFIX}/cmd/pairing"


@pytest.fixture(autouse=True)
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_module, "SETTLE", 0)
    monkeypatch.setattr(agent_module, "ERRORS_DELAY", 0.01)


class Harness:
    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.bluez = FakeBluez()
        self.mqtt = FakePublisher()
        self.streams: list[Stream] | None = []
        self.mpd: MpdStatus | None = MpdStatus("stop")
        self.health: dict[str, Any] = {"cpu_temp": 50.0}
        self.agent: Agent | None = None

    async def _streams(self) -> list[Stream] | None:
        return self.streams

    async def _mpd(self) -> MpdStatus | None:
        return self.mpd

    async def _health(self) -> dict[str, Any]:
        return dict(self.health)

    def build(self) -> Agent:
        config = Config(
            hostname="pi", status_interval=0.02, health_interval=0.02
        )
        self.agent = Agent(
            config,
            loop=asyncio.get_running_loop(),
            bluez=self.bluez,
            read_streams=self._streams,
            read_mpd=self._mpd,
            read_health=self._health,
            model="Raspberry Pi 4 Model B Rev 1.5",
            scheduler=self.clock,
        )
        self.agent.attach(self.mqtt)
        return self.agent

    def json(self, topic: str) -> Any:
        payload = self.mqtt.last(topic)
        return None if payload is None else json.loads(payload)


def scenario(
    clock: FakeClock, body: Callable[[Harness, Agent], Awaitable[None]]
) -> Harness:
    """Run the agent, let ``body`` drive it, then stop it."""
    harness = Harness(clock)

    async def main() -> None:
        agent = harness.build()
        stop = asyncio.Event()
        task = asyncio.create_task(agent.run(stop))
        await settle()
        await body(harness, agent)
        stop.set()
        await asyncio.wait_for(task, 2)

    asyncio.run(main())
    return harness


async def settle() -> None:
    """Let the agent's tasks run a few rounds."""
    await asyncio.sleep(0.06)


def test_start_hides_the_adapter_and_publishes_states(
    clock: FakeClock,
) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        assert h.bluez.names()[:3] == ["hide", "register_agent", "hide"]
        assert h.mqtt.last(PAIRING) == "OFF"
        assert h.json(ERRORS) == {"count": 0, "recent": []}
        assert h.json(BLUETOOTH) == {"paired": [], "connected": []}
        assert h.json(AUDIO)["source"] == "none"
        assert h.json(HEALTH) == {"cpu_temp": 50.0}

    scenario(clock, body)


def test_connect_publishes_discovery_states_then_online(
    clock: FakeClock,
) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        h.mqtt.messages.clear()
        agent.on_mqtt_connected()
        topics = h.mqtt.topics()
        discovery = [t for t in topics if t.startswith("homeassistant/")]
        assert len(discovery) == 16
        assert topics[: len(discovery)] == discovery
        assert topics[-1] == AVAILABILITY
        assert h.mqtt.last(AVAILABILITY) == "online"
        for state in (PAIRING, BLUETOOTH, AUDIO, HEALTH, ERRORS):
            assert state in topics
        assert all(retain for _, _, retain in h.mqtt.messages)

    scenario(clock, body)


def test_home_assistant_restart_republishes_discovery(
    clock: FakeClock,
) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        h.mqtt.messages.clear()
        agent.on_mqtt_message("homeassistant/status", b"offline", False)
        assert h.mqtt.messages == []
        agent.on_mqtt_message("homeassistant/status", b"online", False)
        assert any(t.startswith("homeassistant/") for t in h.mqtt.topics())
        assert h.mqtt.last(AVAILABILITY) == "online"

    scenario(clock, body)


def test_states_are_published_only_when_they_change(clock: FakeClock) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        await settle()
        assert h.mqtt.topics().count(BLUETOOTH) == 1
        assert h.mqtt.topics().count(AUDIO) == 1
        h.mpd = MpdStatus("play", title="News")
        await settle()
        assert h.mqtt.topics().count(AUDIO) == 2
        assert h.json(AUDIO)["title"] == "News"

    scenario(clock, body)


def test_pairing_button_opens_extends_and_closes(clock: FakeClock) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        h.bluez.calls.clear()
        agent.on_mqtt_message(CMD, b"OPEN", False)
        await settle()
        assert h.mqtt.last(PAIRING) == "ON"
        assert ("show", 120, False) in h.bluez.calls
        clock.advance(100)
        agent.on_mqtt_message(CMD, b"OPEN", False)
        await settle()
        assert ("show", 120, True) in h.bluez.calls
        clock.advance(100)
        assert agent.window.is_open
        clock.advance(20)
        await settle()
        assert not agent.window.is_open
        assert h.mqtt.last(PAIRING) == "OFF"
        assert h.bluez.names()[-1] != "show"
        assert "hide" in h.bluez.names()
        assert not h.bluez.adapter["Discoverable"]

    scenario(clock, body)


def test_retained_command_is_ignored(clock: FakeClock) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        agent.on_mqtt_message(CMD, b"OPEN", True)
        await settle()
        assert not agent.window.is_open
        assert h.mqtt.last(PAIRING) == "OFF"

    scenario(clock, body)


def test_failed_show_closes_the_window(clock: FakeClock) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        h.bluez.fail.add("show")
        agent.on_mqtt_message(CMD, b"", False)
        await settle()
        assert not agent.window.is_open
        assert h.mqtt.last(PAIRING) == "OFF"

    scenario(clock, body)


def test_bluez_restart_closes_the_window(clock: FakeClock) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        agent.window.open()
        await settle()
        h.bluez.calls.clear()
        agent.on_bluez_event(Event.APPEARED)
        await settle()
        assert not agent.window.is_open
        assert h.mqtt.last(PAIRING) == "OFF"
        assert "register_agent" in h.bluez.names()
        assert h.bluez.names().count("hide") >= 1

    scenario(clock, body)


def test_bluez_appeared_registers_even_if_the_adapter_is_not_ready(
    clock: FakeClock, caplog: pytest.LogCaptureFixture
) -> None:
    # Right after bluetoothd starts the adapter cannot be hidden yet; the
    # agent must still register, and the failure is only a warning.
    async def body(h: Harness, agent: Agent) -> None:
        h.bluez.fail.add("hide")
        h.bluez.calls.clear()
        agent.on_bluez_event(Event.APPEARED)
        await settle()
        adapter_calls = [
            n for n in h.bluez.names() if n != "managed_objects"
        ]
        assert adapter_calls == ["hide", "register_agent", "hide"]

    with caplog.at_level("WARNING", logger="pi_agent.agent"):
        scenario(clock, body)
    assert not [r for r in caplog.records if r.levelname == "ERROR"]


def test_bluez_gone_closes_the_window(clock: FakeClock) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        agent.window.open()
        agent.on_bluez_event(Event.GONE)
        assert not agent.window.is_open

    scenario(clock, body)


def test_adapter_closed_by_bluez_ends_the_window(clock: FakeClock) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        agent.window.open()
        await settle()
        # BlueZ's DiscoverableTimeout fired.
        h.bluez.adapter.update(Discoverable=False)
        agent.on_bluez_event(Event.ADAPTER_CLOSED)
        await settle()
        assert not agent.window.is_open
        assert h.mqtt.last(PAIRING) == "OFF"

    scenario(clock, body)


def test_own_hide_while_extending_keeps_the_window(clock: FakeClock) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        agent.window.open()
        agent.window.open()
        # The signal from the brief hide of the extension arrives; by the
        # time it is checked the adapter is open again.
        agent.on_bluez_event(Event.ADAPTER_CLOSED)
        await settle()
        assert agent.window.is_open
        assert h.mqtt.last(PAIRING) == "ON"

    scenario(clock, body)


def test_device_paired_in_the_window_is_trusted(clock: FakeClock) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        phone = h.bluez.add_device("AA:BB:CC:DD:EE:01", "Pixel 8")
        stranger = h.bluez.add_device(
            "AA:BB:CC:DD:EE:02", "Other", Paired=True
        )
        agent.window.open()
        assert agent.gate.allow_pairing(phone)
        objects = h.bluez.objects
        objects[phone]["org.bluez.Device1"].update(Paired=True, Connected=True)
        agent.window.close()
        agent.on_bluez_event(Event.CHANGED)
        await settle()
        assert ("trust", phone) in h.bluez.calls
        assert ("trust", stranger) not in h.bluez.calls
        assert h.json(BLUETOOTH)["connected"] == [
            {"name": "Pixel 8", "address": "AA:BB:CC:DD:EE:01"}
        ]
        assert agent.is_paired(phone)
        assert not agent.is_paired("/org/bluez/hci0/dev_00")

    scenario(clock, body)


def test_audio_state_uses_the_bluetooth_names(clock: FakeClock) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        h.bluez.add_device(
            "AA:BB:CC:DD:EE:01", "Pixel 8", Paired=True, Connected=True
        )
        h.streams = [
            Stream(
                71,
                "bluez_input",
                Kind.BLUETOOTH,
                "running",
                "AA:BB:CC:DD:EE:01",
            )
        ]
        agent.on_bluez_event(Event.CHANGED)
        await settle()
        assert h.json(AUDIO)["source"] == "bluetooth"
        assert h.json(AUDIO)["device"] == "Pixel 8"

    scenario(clock, body)


def test_bluez_unavailable_keeps_the_agent_running(clock: FakeClock) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        h.bluez.fail.update({"managed_objects", "hide"})
        agent.window.open()
        agent.window.close()
        await settle()
        h.health = {"cpu_temp": 60.0}
        await settle()
        assert h.json(HEALTH) == {"cpu_temp": 60.0}

    scenario(clock, body)


def test_a_failing_reader_does_not_stop_the_loops(clock: FakeClock) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        async def broken() -> None:
            raise RuntimeError("bug")

        agent._read_streams = broken  # type: ignore[assignment]
        agent._read_health = broken  # type: ignore[assignment]
        await settle()
        agent._read_streams = h._streams
        h.mpd = MpdStatus("play", title="Back")
        await settle()
        assert h.json(AUDIO)["title"] == "Back"

    scenario(clock, body)


def test_journal_errors_are_coalesced(clock: FakeClock) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        before = h.mqtt.topics().count(ERRORS)
        for i in range(3):
            agent.on_journal_entry(
                {"MESSAGE": f"e{i}", "_SYSTEMD_UNIT": "x.service"}
            )
        await asyncio.sleep(0.05)
        assert h.mqtt.topics().count(ERRORS) == before + 1
        doc = h.json(ERRORS)
        assert doc["count"] == 3
        assert doc["recent"][0]["msg"] == "e2"

    scenario(clock, body)


def test_stop_hides_an_open_window(clock: FakeClock) -> None:
    async def body(h: Harness, agent: Agent) -> None:
        agent.window.open()
        await settle()
        h.bluez.calls.clear()

    harness = scenario(clock, body)
    adapter_calls = [
        n for n in harness.bluez.names() if n != "managed_objects"
    ]
    assert adapter_calls == ["hide"]
    assert harness.mqtt.last(PAIRING) == "OFF"


def test_bluez_absent_is_a_warning_not_an_error(
    clock: FakeClock, caplog: pytest.LogCaptureFixture
) -> None:
    class Absent(Exception):
        type = "org.freedesktop.DBus.Error.ServiceUnknown"

    async def body(h: Harness, agent: Agent) -> None:
        async def absent() -> None:
            raise Absent("org.bluez was not provided")

        async def broken() -> None:
            raise OSError("boom")

        agent._enqueue(absent)
        agent._enqueue(broken)
        await settle()

    with caplog.at_level("WARNING", logger="pi_agent.agent"):
        scenario(clock, body)
    levels = {
        r.levelname
        for r in caplog.records
        if r.getMessage().startswith("BlueZ call failed")
    }
    assert levels == {"WARNING", "ERROR"}
    absent = [r for r in caplog.records if "ServiceUnknown" in r.getMessage()]
    assert absent and all(r.levelname == "WARNING" for r in absent)
