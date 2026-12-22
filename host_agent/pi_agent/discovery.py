"""Home Assistant MQTT discovery payloads.

One retained config message per entity under
``<discovery_prefix>/<component>/<node_id>/<object_id>/config``, all with
the same ``device`` block so Home Assistant groups them as one device
named after the host. Every entity shares the agent's availability topic,
so stopping the agent (its will publishes ``offline``) makes all of them
unavailable at once.

The state topics carry JSON documents; the entities pick their value out
with ``value_template``. A JSON ``null`` renders as ``None``, which Home
Assistant's MQTT sensors and binary sensors treat as "unknown".
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from . import __version__
from .topics import Topics

# Home Assistant accepts only these characters in the node and object IDs.
_ID_UNSAFE = re.compile(r"[^A-Za-z0-9_-]")


def node_id(hostname: str) -> str:
    """The hostname as Home Assistant accepts it in a discovery topic."""
    return _ID_UNSAFE.sub("_", hostname)


@dataclass(frozen=True)
class Entity:
    """One entity: where its discovery config goes and what it says."""

    component: str
    object_id: str
    name: str
    options: dict[str, Any] = field(default_factory=dict)


# The value of a boolean JSON field as a binary sensor payload: "True",
# "False", or "None" (unknown) for null.
_BOOL_TEMPLATE = "{{{{ value_json.{key} }}}}"
_BOOL_PAYLOADS = {"payload_on": "True", "payload_off": "False"}


def _health_sensor(object_id: str, name: str, **options: Any) -> Entity:
    return Entity(
        "sensor",
        object_id,
        name,
        {
            "value_template": f"{{{{ value_json.{object_id} }}}}",
            "state_class": "measurement",
            "entity_category": "diagnostic",
            **options,
        },
    )


def _health_flag(object_id: str, name: str) -> Entity:
    return Entity(
        "binary_sensor",
        object_id,
        name,
        {
            "value_template": _BOOL_TEMPLATE.format(key=object_id),
            "device_class": "problem",
            "entity_category": "diagnostic",
            **_BOOL_PAYLOADS,
        },
    )


# Values of the audio source sensor; Home Assistant's enum sensors reject
# anything else, so audio.py produces exactly these.
AUDIO_SOURCES = ("none", "bluetooth", "mpd", "bluetooth+mpd")


def entities(topics: Topics) -> list[Entity]:
    """Every entity the agent announces, with its state topic set."""
    pairing = [
        Entity(
            "button",
            "pairing",
            "Open pairing window",
            {
                "command_topic": topics.cmd_pairing,
                "payload_press": "OPEN",
                "icon": "mdi:bluetooth-connect",
            },
        ),
        Entity(
            "binary_sensor",
            "pairing_window",
            "Pairing window",
            {
                "state_topic": topics.state_pairing,
                "payload_on": "ON",
                "payload_off": "OFF",
                "icon": "mdi:bluetooth-audio",
            },
        ),
    ]
    bluetooth = [
        Entity(
            "sensor",
            "paired_devices",
            "Paired devices",
            {
                "value_template": "{{ value_json.paired | length }}",
                "json_attributes_template": (
                    "{{ {'devices': value_json.paired} | tojson }}"
                ),
                "state_class": "measurement",
                "icon": "mdi:cellphone-link",
            },
        ),
        Entity(
            "sensor",
            "connected_device",
            "Connected device",
            {
                "value_template": (
                    "{{ value_json.connected | map(attribute='name')"
                    " | join(', ') or 'none' }}"
                ),
                "json_attributes_template": (
                    "{{ {'devices': value_json.connected} | tojson }}"
                ),
                "icon": "mdi:bluetooth",
            },
        ),
    ]
    for entity in bluetooth:
        entity.options["state_topic"] = topics.state_bluetooth
        entity.options["json_attributes_topic"] = topics.state_bluetooth

    audio = [
        Entity(
            "sensor",
            "audio_source",
            "Audio source",
            {
                "value_template": "{{ value_json.source }}",
                "device_class": "enum",
                "options": list(AUDIO_SOURCES),
                "json_attributes_topic": topics.state_audio,
                "icon": "mdi:speaker",
            },
        ),
        Entity(
            "sensor",
            "now_playing",
            "Now playing",
            {
                "value_template": "{{ value_json.media or 'none' }}",
                "icon": "mdi:music",
            },
        ),
    ]
    for entity in audio:
        entity.options["state_topic"] = topics.state_audio

    health = [
        _health_sensor(
            "cpu_temp",
            "CPU temperature",
            device_class="temperature",
            unit_of_measurement="°C",
            suggested_display_precision=1,
        ),
        _health_flag("undervoltage", "Undervoltage"),
        _health_flag("undervoltage_occurred", "Undervoltage since boot"),
        _health_flag("throttled", "Throttled"),
        _health_flag("throttled_occurred", "Throttled since boot"),
        _health_sensor(
            "memory_used",
            "Memory used",
            unit_of_measurement="%",
            suggested_display_precision=0,
            icon="mdi:memory",
        ),
        _health_sensor(
            "disk_used",
            "Disk used",
            unit_of_measurement="%",
            suggested_display_precision=0,
            icon="mdi:harddisk",
        ),
        _health_sensor(
            "wifi_signal",
            "Wi-Fi signal",
            device_class="signal_strength",
            unit_of_measurement="dBm",
        ),
        # Uptime as the boot time: Home Assistant shows it as "3 days
        # ago", and the state changes only at a reboot instead of filling
        # the recorder with a new value every interval.
        Entity(
            "sensor",
            "last_boot",
            "Last boot",
            {
                "value_template": "{{ value_json.boot_time }}",
                "device_class": "timestamp",
                "entity_category": "diagnostic",
            },
        ),
    ]
    for entity in health:
        entity.options["state_topic"] = topics.state_health

    errors = [
        Entity(
            "sensor",
            "journal_errors",
            "Journal errors",
            {
                "state_topic": topics.state_errors,
                "value_template": "{{ value_json.count }}",
                "json_attributes_topic": topics.state_errors,
                "json_attributes_template": (
                    "{{ {'recent': value_json.recent} | tojson }}"
                ),
                # Counts since the agent started; a restart is a reset.
                "state_class": "total_increasing",
                "entity_category": "diagnostic",
                "icon": "mdi:alert-circle-outline",
            },
        ),
    ]
    return pairing + bluetooth + audio + health + errors


def device_block(hostname: str, model: str) -> dict[str, Any]:
    """The ``device`` that groups the entities in Home Assistant."""
    return {
        "identifiers": [f"pi-agent_{node_id(hostname)}"],
        "name": hostname,
        "manufacturer": "Raspberry Pi Ltd",
        "model": model or "Raspberry Pi",
        "sw_version": __version__,
    }


def messages(
    topics: Topics, hostname: str, model: str
) -> Iterator[tuple[str, str]]:
    """``(topic, payload)`` of every discovery message, payload as JSON."""
    node = node_id(hostname)
    device = device_block(hostname, model)
    origin = {"name": "pi-agent", "sw_version": __version__}
    for entity in entities(topics):
        payload = {
            "name": entity.name,
            "unique_id": f"{node}_{entity.object_id}",
            "availability_topic": topics.availability,
            "payload_available": "online",
            "payload_not_available": "offline",
            "device": device,
            "origin": origin,
            **entity.options,
        }
        yield (
            topics.discovery(entity.component, node, entity.object_id),
            json.dumps(payload, sort_keys=True, ensure_ascii=False),
        )
