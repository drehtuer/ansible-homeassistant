"""The agent's configuration file.

TOML, read with the standard library's ``tomllib``, so no parser package
is needed. The host_agent role templates it; every key has a default, so
an empty file is a valid configuration. Unknown sections and keys are
errors: a misspelt key would otherwise silently fall back to its default.
"""

from __future__ import annotations

import socket
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class ConfigError(ValueError):
    """The configuration file is not valid."""


@dataclass(frozen=True)
class Config:
    """Every setting of the agent, with the defaults the role also uses."""

    # The device name in Home Assistant and part of every topic.
    hostname: str
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1883
    mqtt_keepalive: int = 60
    discovery_prefix: str = "homeassistant"
    # Empty: "pi-agent/<hostname>".
    topic_prefix: str = ""
    bluetooth_adapter: str = "hci0"
    pairing_window: int = 120
    mpd_host: str = "127.0.0.1"
    mpd_port: int = 6600
    status_interval: float = 5.0
    health_interval: float = 60.0
    wifi_interface: str = "wlan0"
    recent_errors: int = 10

    @property
    def prefix(self) -> str:
        """The topic prefix actually used."""
        return self.topic_prefix or f"pi-agent/{self.hostname}"


# TOML section -> {key: (Config field, expected type)}. int is accepted
# where a float is expected; bool is never an int here.
_SCHEMA: dict[str, dict[str, tuple[str, type]]] = {
    "device": {"name": ("hostname", str)},
    "mqtt": {
        "host": ("mqtt_host", str),
        "port": ("mqtt_port", int),
        "keepalive": ("mqtt_keepalive", int),
        "discovery_prefix": ("discovery_prefix", str),
        "topic_prefix": ("topic_prefix", str),
    },
    "bluetooth": {
        "adapter": ("bluetooth_adapter", str),
        "pairing_window": ("pairing_window", int),
    },
    "mpd": {"host": ("mpd_host", str), "port": ("mpd_port", int)},
    "status": {"interval": ("status_interval", float)},
    "health": {
        "interval": ("health_interval", float),
        "wifi_interface": ("wifi_interface", str),
    },
    "errors": {"recent": ("recent_errors", int)},
}

# Fields that must be greater than zero.
_POSITIVE = {
    "mqtt_port",
    "mqtt_keepalive",
    "pairing_window",
    "mpd_port",
    "status_interval",
    "health_interval",
    "recent_errors",
}


def _checked(section: str, key: str, value: Any, expected: type) -> Any:
    """Return ``value`` if it has the expected type, else raise."""
    if isinstance(value, bool):
        ok = False
    elif expected is float:
        ok = isinstance(value, int | float)
        value = float(value) if ok else value
    else:
        ok = isinstance(value, expected)
    if not ok:
        raise ConfigError(
            f"[{section}] {key}: expected {expected.__name__}, got {value!r}"
        )
    return value


def parse_config(
    data: Mapping[str, Any], hostname: str | None = None
) -> Config:
    """Build a Config from parsed TOML.

    ``hostname`` is the fallback for ``[device] name``; it defaults to the
    host's name, which is what Home Assistant should show.
    """
    fields: dict[str, Any] = {}
    for section, values in data.items():
        schema = _SCHEMA.get(section)
        if schema is None:
            raise ConfigError(f"unknown section [{section}]")
        if not isinstance(values, Mapping):
            raise ConfigError(f"[{section}] must be a table")
        for key, value in values.items():
            if key not in schema:
                raise ConfigError(f"[{section}] unknown key {key!r}")
            field, expected = schema[key]
            value = _checked(section, key, value, expected)
            if field in _POSITIVE and value <= 0:
                raise ConfigError(f"[{section}] {key} must be greater than 0")
            fields[field] = value
    fields.setdefault("hostname", hostname or socket.gethostname())
    if not fields["hostname"]:
        raise ConfigError("[device] name must not be empty")
    return Config(**fields)


def load_config(path: Path, hostname: str | None = None) -> Config:
    """Read and check the configuration file at ``path``."""
    try:
        with path.open("rb") as stream:
            data = tomllib.load(stream)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path}: {error}") from error
    return parse_config(data, hostname)
