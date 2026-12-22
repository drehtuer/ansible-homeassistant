"""Entry point: ``python3 -m pi_agent --config /etc/pi-agent/config.toml``.

Builds the real collaborators (system D-Bus, paho, mpd, the journal) and
runs the agent until SIGTERM. ``--check-config`` only reads the
configuration; the host_agent role validates its template with it. The
libraries are imported after the arguments are parsed, so that check
works without them.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import sys
from pathlib import Path

from . import __version__
from .config import Config, ConfigError, load_config

log = logging.getLogger("pi_agent")

DEFAULT_CONFIG = Path("/etc/pi-agent/config.toml")
MODEL = Path("/proc/device-tree/model")

# Python logging levels as syslog priorities.
_PRIORITY = {
    logging.CRITICAL: 2,
    logging.ERROR: 3,
    logging.WARNING: 4,
    logging.INFO: 6,
    logging.DEBUG: 7,
}


class JournalFormatter(logging.Formatter):
    """Prefixes each line with ``<priority>``, which journald parses.

    Without it everything on stdout/stderr is logged at priority info,
    and the agent's own errors would not count as journal errors.
    """

    def format(self, record: logging.LogRecord) -> str:
        priority = _PRIORITY.get(record.levelno, 6)
        return f"<{priority}>{super().format(record)}"


def setup_logging(verbose: bool) -> None:
    handler = logging.StreamHandler(sys.stderr)
    if os.environ.get("JOURNAL_STREAM"):
        # journald adds the time and the unit itself.
        handler.setFormatter(JournalFormatter("%(name)s: %(message)s"))
    else:
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s: %(message)s"
            )
        )
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO, handlers=[handler]
    )


def read_model(path: Path = MODEL) -> str:
    """The board model for the device in Home Assistant."""
    try:
        return path.read_bytes().rstrip(b"\x00").decode().strip()
    except OSError:
        return ""


async def run(config: Config) -> int:
    from dbus_next import BusType
    from dbus_next.aio import MessageBus

    from .agent import Agent
    from .bluez import AGENT_PATH, Bluez, PairingAgent, classify
    from .discovery import node_id
    from .health import HealthReader
    from .journal import JournalWatcher
    from .mqtt import MqttLink, make_client
    from .sources import MpdReader, read_pw_dump

    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, stop.set)

    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    bluez = Bluez(bus, config.bluetooth_adapter)
    mpd = MpdReader(config.mpd_host, config.mpd_port)
    health = HealthReader(wifi_interface=config.wifi_interface)
    agent = Agent(
        config,
        loop=loop,
        bluez=bluez,
        read_streams=read_pw_dump,
        read_mpd=mpd.read,
        read_health=health.read,
        model=read_model(),
    )

    bus.export(AGENT_PATH, PairingAgent(agent.gate, agent.is_paired))

    def on_message(message: object) -> None:
        try:
            event = classify(message, bluez.adapter_path)  # type: ignore[arg-type]
        except (ValueError, IndexError, TypeError) as error:
            log.debug("Unexpected D-Bus signal: %s", error)
            return
        if event is not None:
            agent.on_bluez_event(event)

    bus.add_message_handler(on_message)
    await bluez.add_match_rules()

    link = MqttLink(
        make_client(f"pi-agent-{node_id(config.hostname)}"),
        agent.topics,
        loop,
        agent.on_mqtt_connected,
        agent.on_mqtt_message,
    )
    agent.attach(link)
    link.start(config.mqtt_host, config.mqtt_port, config.mqtt_keepalive)

    journal = JournalWatcher(agent.on_journal_entry)
    journal.start(loop)
    log.info("pi-agent %s started for %s", __version__, config.hostname)
    try:
        await agent.run(stop)
    finally:
        journal.stop()
        link.stop()
        mpd.close()
        bus.disconnect()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pi-agent",
        description="Bridge between this host and Home Assistant over MQTT.",
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument(
        "--check-config",
        action="store_true",
        help="read the configuration, report errors and exit",
    )
    parser.add_argument("--verbose", action="store_true", help="debug logging")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except (OSError, ConfigError) as error:
        print(f"pi-agent: {error}", file=sys.stderr)
        return 2
    if args.check_config:
        return 0

    setup_logging(args.verbose)
    return asyncio.run(run(config))


if __name__ == "__main__":
    sys.exit(main())
