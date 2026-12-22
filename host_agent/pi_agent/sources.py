"""Reading the audio sources: ``pw-dump`` and mpd.

Thin I/O around ``audio.py``. Both readers return None when their source
cannot be read (PipeWire or mpd not running yet, restarting), and the
agent carries on with what it has. python3-mpd is imported when the mpd
reader first connects, so tests can hand in a fake client instead.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable, Sequence
from typing import Any

from .audio import MpdStatus, Stream, parse_pw_dump
from .health import run_command

log = logging.getLogger(__name__)


async def read_pw_dump(
    command: Sequence[str] = ("pw-dump",), timeout: float = 5.0
) -> list[Stream] | None:
    """The audio streams PipeWire has now, or None."""
    output = await run_command(command, timeout)
    if output is None:
        return None
    try:
        data = json.loads(output)
    except json.JSONDecodeError as error:
        log.warning("pw-dump printed no valid JSON: %s", error)
        return None
    if not isinstance(data, list):
        log.warning("pw-dump printed %s, not an array", type(data).__name__)
        return None
    return parse_pw_dump(data)


def _default_client() -> Any:
    from mpd.asyncio import MPDClient  # python3-mpd, on the Pi only

    return MPDClient()


def _errors() -> tuple[type[BaseException], ...]:
    try:
        from mpd import MPDError
    except ImportError:  # the tests' fake client raises OSError only
        return (OSError, TimeoutError)
    return (OSError, TimeoutError, MPDError)


class MpdReader:
    """mpd's state over one kept-open connection, reconnecting as needed."""

    def __init__(
        self,
        host: str,
        port: int,
        client_factory: Callable[[], Any] = _default_client,
        timeout: float = 5.0,
    ) -> None:
        self._host = host
        self._port = port
        self._factory = client_factory
        self._timeout = timeout
        self._client: Any = None

    async def read(self) -> MpdStatus | None:
        try:
            return await asyncio.wait_for(self._read(), self._timeout)
        except _errors() as error:
            if self._client is not None:
                log.info(
                    "Lost mpd at %s:%s: %s", self._host, self._port, error
                )
            self.close()
            return None

    async def _read(self) -> MpdStatus:
        if self._client is None:
            client = self._factory()
            await client.connect(self._host, self._port)
            self._client = client
            log.info("Connected to mpd at %s:%s", self._host, self._port)
        status = await self._client.status()
        song = await self._client.currentsong()
        return MpdStatus.from_mpd(status, song)

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.disconnect()
            finally:
                self._client = None
