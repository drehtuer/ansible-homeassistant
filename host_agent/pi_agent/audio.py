"""Which audio source is playing, from ``pw-dump``, mpd and BlueZ.

PipeWire knows every stream that reaches the sound card: a phone's A2DP
stream is a node created by the bluez5 plugin, mpd's is a client stream.
A node in state ``running`` is playing. mpd's own status is preferred
for mpd when it can be read, because it also has the title; BlueZ's
AVRCP player has the title for Bluetooth.

All functions here take parsed data and are tested on recorded and
synthetic ``pw-dump`` output.
"""

from __future__ import annotations

import enum
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .bluetooth import BluetoothState

NODE_TYPE = "PipeWire:Interface:Node"
# A playback stream (mpd, and the bluez5 plugin's default for a phone).
STREAM_OUTPUT = "Stream/Output/Audio"
# With bluez5.a2dp-source-role = input, a phone is a source node instead.
AUDIO_SOURCE = "Audio/Source"

_ADDRESS_IN_NAME = re.compile(r"([0-9A-Fa-f]{2}(?:[_:][0-9A-Fa-f]{2}){5})")


class Kind(enum.Enum):
    BLUETOOTH = "bluetooth"
    MPD = "mpd"
    OTHER = "other"


@dataclass(frozen=True)
class Stream:
    """One audio stream node from ``pw-dump``."""

    node_id: int
    name: str
    kind: Kind
    state: str
    # The phone's address for a Bluetooth stream.
    address: str = ""

    @property
    def running(self) -> bool:
        return self.state == "running"


@dataclass(frozen=True)
class MpdStatus:
    """The fields of mpd's ``status`` and ``currentsong`` the agent uses."""

    state: str  # play, pause or stop
    title: str = ""
    artist: str = ""
    # A radio stream's own name, or the URL that was sent.
    name: str = ""
    file: str = ""

    @classmethod
    def from_mpd(
        cls, status: Mapping[str, Any], song: Mapping[str, Any]
    ) -> MpdStatus:
        def text(value: Any) -> str:
            # mpd repeats a tag as a list when it appears more than once.
            if isinstance(value, list):
                return ", ".join(str(v) for v in value)
            return str(value or "")

        return cls(
            state=text(status.get("state", "stop")),
            title=text(song.get("title")),
            artist=text(song.get("artist")),
            name=text(song.get("name")),
            file=text(song.get("file")),
        )

    @property
    def playing(self) -> bool:
        return self.state == "play"


def _classify(props: Mapping[str, Any]) -> tuple[Kind, str]:
    if props.get("device.api") == "bluez5" or "api.bluez5.address" in props:
        address = str(props.get("api.bluez5.address", ""))
        if not address:
            match = _ADDRESS_IN_NAME.search(str(props.get("node.name", "")))
            address = match.group(1).replace("_", ":") if match else ""
        return Kind.BLUETOOTH, address.upper()
    app = str(props.get("application.name", ""))
    binary = str(props.get("application.process.binary", ""))
    node_name = str(props.get("node.name", ""))
    if (
        app == "Music Player Daemon"
        or binary == "mpd"
        or node_name == "mpd"
        or node_name.startswith("mpd.")
    ):
        return Kind.MPD, ""
    return Kind.OTHER, ""


def parse_pw_dump(objects: Iterable[Mapping[str, Any]]) -> list[Stream]:
    """The audio stream nodes in ``pw-dump``'s JSON array."""
    streams: list[Stream] = []
    for obj in objects:
        if obj.get("type") != NODE_TYPE:
            continue
        info = obj.get("info") or {}
        props = info.get("props") or {}
        media_class = props.get("media.class")
        kind, address = _classify(props)
        if media_class == STREAM_OUTPUT or (
            media_class == AUDIO_SOURCE and kind is Kind.BLUETOOTH
        ):
            streams.append(
                Stream(
                    node_id=int(obj.get("id", -1)),
                    name=str(props.get("node.name", "")),
                    kind=kind,
                    state=str(info.get("state", "")),
                    address=address,
                )
            )
    return streams


@dataclass(frozen=True)
class AudioState:
    """The ``state/audio`` document."""

    source: str = "none"
    title: str = ""
    artist: str = ""
    # The phone's name while Bluetooth plays.
    device: str = ""

    @property
    def media(self) -> str:
        """``Artist - Title``, or whichever of the two is known."""
        return " - ".join(part for part in (self.artist, self.title) if part)

    def as_json(self) -> dict[str, str]:
        return {
            "source": self.source,
            "title": self.title,
            "artist": self.artist,
            "device": self.device,
            "media": self.media,
        }


def _mpd_title(mpd: MpdStatus) -> str:
    if mpd.title:
        return mpd.title
    # A stream without tags: its station name, else the last part of the
    # URL, which for Home Assistant's TTS is the file name.
    if mpd.name:
        return mpd.name
    return mpd.file.rstrip("/").rsplit("/", 1)[-1]


def active_audio(
    streams: Sequence[Stream] | None,
    mpd: MpdStatus | None,
    bluetooth: BluetoothState,
) -> AudioState:
    """Combine the three views into one state.

    ``None`` means the view could not be read: without ``pw-dump``
    Bluetooth counts as silent, without mpd's status its PipeWire stream
    decides. When both play (they are mixed), mpd's title is shown: it is
    usually a Home Assistant announcement, which is what is worth seeing.
    """
    streams = streams or []
    bt_streams = [s for s in streams if s.kind is Kind.BLUETOOTH and s.running]
    if mpd is not None:
        mpd_playing = mpd.playing
    else:
        mpd_playing = any(s.kind is Kind.MPD and s.running for s in streams)

    device = ""
    bt_title = bt_artist = ""
    if bt_streams:
        address = bt_streams[0].address
        device = bluetooth.name_of(address) if address else ""
        track = bluetooth.tracks.get(address)
        if track is not None:
            bt_title, bt_artist = track.title, track.artist

    if mpd_playing and bt_streams:
        source = "bluetooth+mpd"
    elif mpd_playing:
        source = "mpd"
    elif bt_streams:
        source = "bluetooth"
    else:
        return AudioState()

    if mpd_playing and mpd is not None:
        title, artist = _mpd_title(mpd), mpd.artist
    elif mpd_playing:
        title, artist = "", ""
    else:
        title, artist = bt_title, bt_artist
    return AudioState(source=source, title=title, artist=artist, device=device)
