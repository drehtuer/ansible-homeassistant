"""The paho wrapper: will, subscriptions, hand-over to the event loop."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from paho.mqtt import client as paho
from paho.mqtt.reasoncodes import ReasonCode
from pi_agent.mqtt import MqttLink, make_client
from pi_agent.topics import Topics

TOPICS = Topics("pi-agent/pi")


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.on_connect: Any = None
        self.on_connect_fail: Any = None
        self.on_disconnect: Any = None
        self.on_message: Any = None
        self.publish_rc_error: Exception | None = None
        self.connected = True

    def is_connected(self) -> bool:
        return self.connected

    def __getattr__(self, name: str) -> Any:
        def record(*args: Any, **kwargs: Any) -> Any:
            self.calls.append((name, args, kwargs))
            if name == "publish":
                return SimpleNamespace(wait_for_publish=self._wait)
            return None

        return record

    def _wait(self, timeout: float) -> None:
        if self.publish_rc_error:
            raise self.publish_rc_error

    def names(self) -> list[str]:
        return [c[0] for c in self.calls]


class Recorder:
    def __init__(self) -> None:
        self.connected = 0
        self.messages: list[tuple[str, bytes, bool]] = []

    def on_connected(self) -> None:
        self.connected += 1

    def on_message(self, topic: str, payload: bytes, retained: bool) -> None:
        self.messages.append((topic, payload, retained))


def make_link(loop: asyncio.AbstractEventLoop):
    client = FakeClient()
    recorder = Recorder()
    link = MqttLink(
        client, TOPICS, loop, recorder.on_connected, recorder.on_message
    )
    return client, recorder, link


def test_start_sets_the_will_before_connecting() -> None:
    loop = asyncio.new_event_loop()
    try:
        client, _, link = make_link(loop)
        link.start("127.0.0.1", 1883, 60)
        assert client.names() == [
            "will_set",
            "reconnect_delay_set",
            "connect_async",
            "loop_start",
        ]
        assert client.calls[0] == (
            "will_set",
            ("pi-agent/pi/availability", "offline"),
            {"qos": 1, "retain": True},
        )
        assert client.calls[2][1] == ("127.0.0.1", 1883, 60)
    finally:
        loop.close()


def test_connect_subscribes_and_reaches_the_loop() -> None:
    async def scenario() -> None:
        client, recorder, _ = make_link(asyncio.get_running_loop())
        success = ReasonCode(paho.PacketTypes.CONNACK, identifier=0)
        # Called from paho's thread in real life.
        client.on_connect(client, None, None, success, None)
        assert client.calls == [
            (
                "subscribe",
                (
                    [
                        ("pi-agent/pi/cmd/pairing", 1),
                        ("homeassistant/status", 1),
                    ],
                ),
                {},
            )
        ]
        await asyncio.sleep(0)
        assert recorder.connected == 1

    asyncio.run(scenario())


def test_refused_connection_does_nothing() -> None:
    async def scenario() -> None:
        client, recorder, _ = make_link(asyncio.get_running_loop())
        refused = ReasonCode(paho.PacketTypes.CONNACK, "Not authorized")
        client.on_connect(client, None, None, refused, None)
        await asyncio.sleep(0)
        assert client.calls == []
        assert recorder.connected == 0

    asyncio.run(scenario())


def test_connection_failures_are_logged_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    loop = asyncio.new_event_loop()
    try:
        client, _, _ = make_link(loop)
        with caplog.at_level("WARNING", logger="pi_agent.mqtt"):
            client.on_connect_fail(client, None)
            client.on_connect_fail(client, None)
        assert len(caplog.records) == 1
        # After a successful connection, the next failure is news again.
        success = ReasonCode(paho.PacketTypes.CONNACK, identifier=0)
        client.on_connect(client, None, None, success, None)
        caplog.clear()
        with caplog.at_level("WARNING", logger="pi_agent.mqtt"):
            client.on_connect_fail(client, None)
        assert len(caplog.records) == 1
    finally:
        loop.close()


def test_messages_reach_the_loop() -> None:
    async def scenario() -> None:
        client, recorder, _ = make_link(asyncio.get_running_loop())
        message = paho.MQTTMessage(topic=b"pi-agent/pi/cmd/pairing")
        message.payload = b"OPEN"
        message.retain = False
        client.on_message(client, None, message)
        await asyncio.sleep(0)
        assert recorder.messages == [
            ("pi-agent/pi/cmd/pairing", b"OPEN", False)
        ]

    asyncio.run(scenario())


def test_stop_publishes_offline_then_disconnects() -> None:
    loop = asyncio.new_event_loop()
    try:
        client, _, link = make_link(loop)
        link.stop()
        assert client.names() == ["publish", "disconnect", "loop_stop"]
        assert client.calls[0][1] == ("pi-agent/pi/availability", "offline")
        assert client.calls[0][2] == {"qos": 1, "retain": True}
        # The connection dropped while waiting: stopping still works.
        client.calls.clear()
        client.publish_rc_error = RuntimeError("not connected")
        link.stop()
        assert client.names() == ["publish", "disconnect", "loop_stop"]
        # Never connected: no offline to send, and no waiting for paho's
        # thread, which may be stuck in a connection attempt.
        client.calls.clear()
        client.connected = False
        link.stop()
        assert client.names() == ["disconnect"]
    finally:
        loop.close()


def test_publish_is_retained_qos1() -> None:
    loop = asyncio.new_event_loop()
    try:
        client, _, link = make_link(loop)
        link.publish("t", "p")
        link.publish("u", "q", retain=False)
        assert client.calls == [
            ("publish", ("t", "p"), {"qos": 1, "retain": True}),
            ("publish", ("u", "q"), {"qos": 1, "retain": False}),
        ]
    finally:
        loop.close()


def test_make_client_uses_the_version_2_callbacks() -> None:
    client = make_client("pi-agent-test")
    assert isinstance(client, paho.Client)
    assert client._callback_api_version is paho.CallbackAPIVersion.VERSION2
    assert client._client_id == b"pi-agent-test"


def test_real_client_accepts_the_link() -> None:
    # The callbacks are assignable on a real client, with the signature
    # paho 2.x calls them with.
    loop = asyncio.new_event_loop()
    try:
        client = make_client("pi-agent-test")
        MqttLink(client, TOPICS, loop, lambda: None, lambda t, p, r: None)
        assert client.on_connect is not None
        assert client.on_message is not None
        assert client.on_disconnect is not None
    finally:
        loop.close()


def test_disconnect_levels(caplog: pytest.LogCaptureFixture) -> None:
    loop = asyncio.new_event_loop()
    try:
        client, _, _ = make_link(loop)
        normal = ReasonCode(paho.PacketTypes.DISCONNECT, identifier=0)
        lost = ReasonCode(paho.PacketTypes.DISCONNECT, "Unspecified error")
        with caplog.at_level("INFO", logger="pi_agent.mqtt"):
            client.on_disconnect(client, None, None, normal, None)
            client.on_disconnect(client, None, None, lost, None)
        assert [r.levelname for r in caplog.records] == ["INFO", "WARNING"]
    finally:
        loop.close()
