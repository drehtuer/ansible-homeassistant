"""The discovery payloads Home Assistant builds the entities from."""

from __future__ import annotations

import json
from typing import Any

import jinja2
import pytest
from pi_agent import __version__
from pi_agent.audio import AudioState
from pi_agent.bluetooth import BluetoothState, Device
from pi_agent.discovery import AUDIO_SOURCES, messages, node_id
from pi_agent.health import Throttling
from pi_agent.journal import ErrorLog, JournalError
from pi_agent.topics import Topics

TOPICS = Topics("pi-agent/yogsothoth")
MODEL = "Raspberry Pi 4 Model B Rev 1.5"


def payloads() -> dict[str, dict[str, Any]]:
    return {
        topic: json.loads(payload)
        for topic, payload in messages(TOPICS, "yogsothoth", MODEL)
    }


def by_object(object_id: str) -> dict[str, Any]:
    (payload,) = [
        p for t, p in payloads().items() if t.split("/")[3] == object_id
    ]
    return payload


def test_topics_and_unique_ids() -> None:
    result = payloads()
    expected = {
        "homeassistant/button/yogsothoth/pairing/config",
        "homeassistant/binary_sensor/yogsothoth/pairing_window/config",
        "homeassistant/sensor/yogsothoth/paired_devices/config",
        "homeassistant/sensor/yogsothoth/connected_device/config",
        "homeassistant/sensor/yogsothoth/audio_source/config",
        "homeassistant/sensor/yogsothoth/now_playing/config",
        "homeassistant/sensor/yogsothoth/cpu_temp/config",
        "homeassistant/binary_sensor/yogsothoth/undervoltage/config",
        "homeassistant/binary_sensor/yogsothoth/undervoltage_occurred/config",
        "homeassistant/binary_sensor/yogsothoth/throttled/config",
        "homeassistant/binary_sensor/yogsothoth/throttled_occurred/config",
        "homeassistant/sensor/yogsothoth/memory_used/config",
        "homeassistant/sensor/yogsothoth/disk_used/config",
        "homeassistant/sensor/yogsothoth/wifi_signal/config",
        "homeassistant/sensor/yogsothoth/last_boot/config",
        "homeassistant/sensor/yogsothoth/journal_errors/config",
    }
    assert set(result) == expected
    unique_ids = [p["unique_id"] for p in result.values()]
    assert len(set(unique_ids)) == len(unique_ids)
    for topic, payload in result.items():
        assert payload["unique_id"] == f"yogsothoth_{topic.split('/')[3]}"


def test_every_entity_is_one_device_with_availability() -> None:
    for payload in payloads().values():
        assert (
            payload["availability_topic"] == "pi-agent/yogsothoth/availability"
        )
        assert payload["payload_available"] == "online"
        assert payload["payload_not_available"] == "offline"
        assert payload["device"] == {
            "identifiers": ["pi-agent_yogsothoth"],
            "name": "yogsothoth",
            "manufacturer": "Raspberry Pi Ltd",
            "model": MODEL,
            "sw_version": __version__,
        }
        assert payload["origin"]["name"] == "pi-agent"
        assert payload["name"]


def test_every_non_button_has_a_state_topic() -> None:
    for topic, payload in payloads().items():
        if "/button/" in topic:
            assert "state_topic" not in payload
        else:
            assert payload["state_topic"].startswith(
                "pi-agent/yogsothoth/state/"
            )


def test_pairing_button_and_sensor() -> None:
    button = by_object("pairing")
    assert button["command_topic"] == "pi-agent/yogsothoth/cmd/pairing"
    sensor = by_object("pairing_window")
    assert sensor["state_topic"] == "pi-agent/yogsothoth/state/pairing"
    assert (sensor["payload_on"], sensor["payload_off"]) == ("ON", "OFF")


def test_custom_prefixes() -> None:
    topics = Topics("agents/pi", discovery_prefix="ha")
    result = dict(messages(topics, "pi", ""))
    assert "ha/button/pi/pairing/config" in result
    payload = json.loads(result["ha/button/pi/pairing/config"])
    assert payload["command_topic"] == "agents/pi/cmd/pairing"
    # No model known: still a valid device.
    assert payload["device"]["model"] == "Raspberry Pi"


def test_node_id_is_sanitised() -> None:
    assert node_id("pi.local") == "pi_local"
    assert node_id("my-pi_2") == "my-pi_2"


def test_payloads_are_deterministic() -> None:
    first = list(messages(TOPICS, "yogsothoth", MODEL))
    assert first == list(messages(TOPICS, "yogsothoth", MODEL))


# --- The templates against the documents the agent publishes ---------
#
# Home Assistant renders value_template with Jinja2 and value_json set to
# the parsed payload. Plain Jinja2 plus a tojson filter is close enough
# to catch a template that does not fit the document.


def render(template: str, doc: Any) -> str:
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    env.filters["tojson"] = json.dumps
    return env.from_string(template).render(value_json=doc)


def roundtrip(doc: Any) -> Any:
    return json.loads(json.dumps(doc))


def test_bluetooth_templates() -> None:
    state = BluetoothState(
        devices=(
            Device("/a", "AA:BB:CC:DD:EE:01", "Pixel 8", True, True, True),
            Device("/b", "AA:BB:CC:DD:EE:02", "iPad", True, True, False),
        )
    )
    doc = roundtrip(state.as_json())
    paired = by_object("paired_devices")
    assert render(paired["value_template"], doc) == "2"
    attributes = json.loads(render(paired["json_attributes_template"], doc))
    assert attributes["devices"][1] == {
        "name": "iPad",
        "address": "AA:BB:CC:DD:EE:02",
    }
    connected = by_object("connected_device")
    assert render(connected["value_template"], doc) == "Pixel 8"
    none = roundtrip(BluetoothState().as_json())
    assert render(connected["value_template"], none) == "none"


def test_audio_templates() -> None:
    source = by_object("audio_source")
    now_playing = by_object("now_playing")
    playing = roundtrip(
        AudioState(source="mpd", title="Song", artist="Band").as_json()
    )
    assert render(source["value_template"], playing) == "mpd"
    assert render(now_playing["value_template"], playing) == "Band - Song"
    idle = roundtrip(AudioState().as_json())
    assert render(source["value_template"], idle) == "none"
    assert render(now_playing["value_template"], idle) == "none"
    assert source["options"] == list(AUDIO_SOURCES)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (0x0, "False"),
        (0x50005, "True"),
    ],
)
def test_undervoltage_template(raw: int, expected: str) -> None:
    sensor = by_object("undervoltage")
    doc = roundtrip(Throttling(raw).as_json())
    assert render(sensor["value_template"], doc) == expected
    assert expected in (sensor["payload_on"], sensor["payload_off"])


def test_unknown_health_values_render_as_none() -> None:
    # Home Assistant treats the payload "None" as unknown.
    doc = roundtrip({"cpu_temp": None, "undervoltage": None})
    assert render(by_object("cpu_temp")["value_template"], doc) == "None"
    assert render(by_object("undervoltage")["value_template"], doc) == "None"


def test_health_templates_match_the_document_keys() -> None:
    doc = roundtrip(
        {
            **Throttling(0).as_json(),
            "cpu_temp": 48.2,
            "memory_used": 41.0,
            "disk_used": 12.5,
            "wifi_signal": -55.0,
            "boot_time": "2026-12-22T06:00:00+00:00",
            "uptime": 3600,
        }
    )
    health = [
        p
        for p in payloads().values()
        if p.get("state_topic", "").endswith("/state/health")
    ]
    assert len(health) == 9
    for payload in health:
        assert render(payload["value_template"], doc) not in ("", "None")


def test_errors_template() -> None:
    log = ErrorLog(recent=2)
    log.add(JournalError("2026-12-22T06:00:00+00:00", "mpd.service", "boom"))
    doc = roundtrip(log.as_json())
    sensor = by_object("journal_errors")
    assert render(sensor["value_template"], doc) == "1"
    attributes = json.loads(render(sensor["json_attributes_template"], doc))
    assert attributes["recent"][0]["unit"] == "mpd.service"
