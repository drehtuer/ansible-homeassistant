from __future__ import annotations

from pathlib import Path

import pytest
from pi_agent.config import Config, ConfigError, load_config, parse_config


def test_empty_config_uses_defaults() -> None:
    config = parse_config({}, hostname="yogsothoth")
    assert config == Config(hostname="yogsothoth")
    assert config.prefix == "pi-agent/yogsothoth"
    assert config.pairing_window == 120


def test_hostname_defaults_to_the_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("socket.gethostname", lambda: "somehost")
    assert parse_config({}).hostname == "somehost"


def test_all_sections(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        """
[device]
name = "pi"

[mqtt]
host = "127.0.0.1"
port = 1884
keepalive = 30
discovery_prefix = "ha"
topic_prefix = "agents/pi"

[bluetooth]
adapter = "hci1"
pairing_window = 60

[mpd]
host = "localhost"
port = 6601

[status]
interval = 2

[health]
interval = 30.5
wifi_interface = "wlan1"

[errors]
recent = 5
"""
    )
    config = load_config(path)
    assert config.hostname == "pi"
    assert config.mqtt_port == 1884
    assert config.mqtt_keepalive == 30
    assert config.discovery_prefix == "ha"
    assert config.prefix == "agents/pi"
    assert config.bluetooth_adapter == "hci1"
    assert config.pairing_window == 60
    assert config.mpd_host == "localhost"
    assert config.mpd_port == 6601
    # An int is fine where a float is expected.
    assert config.status_interval == 2.0
    assert isinstance(config.status_interval, float)
    assert config.health_interval == 30.5
    assert config.wifi_interface == "wlan1"
    assert config.recent_errors == 5


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"mqtt": {"hots": "x"}}, "unknown key 'hots'"),
        ({"mqttt": {}}, "unknown section"),
        ({"mqtt": "x"}, "must be a table"),
        ({"mqtt": {"port": "1883"}}, "expected int"),
        ({"mqtt": {"port": True}}, "expected int"),
        ({"status": {"interval": "5"}}, "expected float"),
        ({"bluetooth": {"pairing_window": 0}}, "greater than 0"),
        ({"errors": {"recent": -1}}, "greater than 0"),
        ({"device": {"name": ""}}, "must not be empty"),
    ],
)
def test_invalid(data: dict, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse_config(data, hostname="pi")


def test_invalid_toml(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[mqtt\n")
    with pytest.raises(ConfigError, match=r"config\.toml"):
        load_config(path)
