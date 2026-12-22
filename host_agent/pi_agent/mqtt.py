"""The MQTT connection (python3-paho-mqtt 2.x, callback API version 2).

paho runs its network loop in its own thread (``loop_start``), which also
reconnects with a back-off after the broker restarts, including when the
broker is not up yet at boot. Its callbacks are handed to the asyncio
loop with ``call_soon_threadsafe``, so the agent's code runs in one
thread only. ``publish`` is thread-safe in paho and called directly.

The will is ``offline`` on the availability topic, retained: if the
agent dies or loses the connection, the broker tells Home Assistant.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from .topics import Topics

log = logging.getLogger(__name__)

QOS = 1


def make_client(client_id: str) -> Any:
    """A paho client with the 2.x callback signatures."""
    from paho.mqtt import client as mqtt

    return mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
    )


class MqttLink:
    """One broker connection and the topics the agent subscribes to.

    ``on_connected()`` runs after every (re)connect, ``on_message(topic,
    payload, retained)`` for each message on a subscribed topic; both in
    the asyncio loop.
    """

    def __init__(
        self,
        client: Any,
        topics: Topics,
        loop: asyncio.AbstractEventLoop,
        on_connected: Callable[[], None],
        on_message: Callable[[str, bytes, bool], None],
    ) -> None:
        self._client = client
        self._topics = topics
        self._loop = loop
        self._on_connected = on_connected
        self._on_message = on_message
        self._failing = False
        client.on_connect = self._handle_connect
        client.on_connect_fail = self._handle_connect_fail
        client.on_disconnect = self._handle_disconnect
        client.on_message = self._handle_message

    def start(self, host: str, port: int, keepalive: int) -> None:
        """Connect in the background; returns at once."""
        self._client.will_set(
            self._topics.availability, "offline", qos=QOS, retain=True
        )
        self._client.reconnect_delay_set(min_delay=1, max_delay=60)
        self._client.connect_async(host, port, keepalive)
        self._client.loop_start()

    def publish(self, topic: str, payload: str, retain: bool = True) -> None:
        # A message published while disconnected may be lost; the agent
        # republishes every state on the next connect anyway.
        self._client.publish(topic, payload, qos=QOS, retain=retain)

    def stop(self, timeout: float = 5.0) -> None:
        """Say ``offline`` (a clean disconnect sends no will), then stop.

        Without a connection there is nobody to tell, and paho's thread
        may sit in a connection attempt that ``loop_stop`` would wait
        for; it is a daemon thread and ends with the process instead.
        """
        if not self._client.is_connected():
            self._client.disconnect()
            return
        info = self._client.publish(
            self._topics.availability, "offline", qos=QOS, retain=True
        )
        try:
            info.wait_for_publish(timeout)
        except (RuntimeError, ValueError) as error:
            # Lost the connection meanwhile: the will does it.
            log.debug("offline not published: %s", error)
        self._client.disconnect()
        self._client.loop_stop()

    # paho thread -------------------------------------------------------

    def _handle_connect(
        self,
        client: Any,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any,
    ) -> None:
        if reason_code.is_failure:
            log.error("Broker refused the connection: %s", reason_code)
            return
        self._failing = False
        log.info("Connected to the broker")
        # Subscribed here, not once: a reconnect with a clean session has
        # forgotten them.
        client.subscribe(
            [(self._topics.cmd_pairing, QOS), (self._topics.ha_status, QOS)]
        )
        self._loop.call_soon_threadsafe(self._on_connected)

    def _handle_connect_fail(self, client: Any, userdata: Any) -> None:
        # paho retries by itself; say so once, not at every attempt.
        if not self._failing:
            self._failing = True
            log.warning("Broker not reachable; retrying")

    def _handle_disconnect(
        self,
        client: Any,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any,
    ) -> None:
        # Reason 0 is our own disconnect() at shutdown.
        level = logging.INFO if reason_code == 0 else logging.WARNING
        log.log(level, "Disconnected from the broker: %s", reason_code)

    def _handle_message(
        self, client: Any, userdata: Any, message: Any
    ) -> None:
        self._loop.call_soon_threadsafe(
            self._on_message,
            message.topic,
            bytes(message.payload),
            bool(message.retain),
        )
