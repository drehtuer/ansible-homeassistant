"""The active stream from pw-dump output, mpd and BlueZ."""

from __future__ import annotations

import copy

from conftest import load_json
from pi_agent.audio import (
    AudioState,
    Kind,
    MpdStatus,
    Stream,
    active_audio,
    parse_pw_dump,
)
from pi_agent.bluetooth import BluetoothState, Device, Track

PHONE = "AA:BB:CC:DD:EE:01"
BLUETOOTH = BluetoothState(
    devices=(
        Device(
            "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_01",
            PHONE,
            "Pixel 8",
            paired=True,
            trusted=True,
            connected=True,
        ),
    ),
    tracks={PHONE: Track("playing", "Song", "Band")},
)


def test_pw_dump_bluetooth_streams() -> None:
    streams = parse_pw_dump(load_json("pw-dump-bluetooth.json"))
    # The sink, devices, client, link and metadata are not streams.
    assert [(s.node_id, s.kind, s.state) for s in streams] == [
        (71, Kind.BLUETOOTH, "running"),
        (81, Kind.MPD, "suspended"),
    ]
    assert streams[0].address == PHONE
    assert streams[0].running
    assert not streams[1].running


def test_pw_dump_mpd_streams() -> None:
    streams = parse_pw_dump(load_json("pw-dump-mpd.json"))
    assert [(s.kind, s.state) for s in streams] == [(Kind.MPD, "running")]


def test_bluetooth_as_audio_source_node() -> None:
    # bluez5.a2dp-source-role = input: an Audio/Source, address only in
    # the node name.
    data = copy.deepcopy(load_json("pw-dump-bluetooth.json"))
    node = next(o for o in data if o["id"] == 71)
    props = node["info"]["props"]
    props["media.class"] = "Audio/Source"
    del props["api.bluez5.address"]
    (stream,) = [s for s in parse_pw_dump(data) if s.kind is Kind.BLUETOOTH]
    assert stream.address == PHONE


def test_other_streams_and_sources_are_classified() -> None:
    data = [
        {
            "id": 5,
            "type": "PipeWire:Interface:Node",
            "info": {
                "state": "running",
                "props": {
                    "media.class": "Stream/Output/Audio",
                    "application.name": "speaker-test",
                    "node.name": "speaker-test",
                },
            },
        },
        {
            # A non-Bluetooth source (a microphone) is not a stream.
            "id": 6,
            "type": "PipeWire:Interface:Node",
            "info": {
                "state": "running",
                "props": {"media.class": "Audio/Source", "node.name": "mic"},
            },
        },
        {"id": 7, "type": "PipeWire:Interface:Node", "info": None},
    ]
    assert parse_pw_dump(data) == [
        Stream(5, "speaker-test", Kind.OTHER, "running")
    ]


def test_bluetooth_playing() -> None:
    streams = parse_pw_dump(load_json("pw-dump-bluetooth.json"))
    state = active_audio(streams, MpdStatus("stop"), BLUETOOTH)
    assert state == AudioState(
        source="bluetooth", title="Song", artist="Band", device="Pixel 8"
    )
    assert state.as_json()["media"] == "Band - Song"


def test_bluetooth_without_track_information() -> None:
    streams = parse_pw_dump(load_json("pw-dump-bluetooth.json"))
    state = active_audio(streams, None, BluetoothState())
    # The device is unknown to BlueZ's state: its address stands in.
    assert state == AudioState(source="bluetooth", device=PHONE)
    assert state.media == ""


def test_mpd_playing_upnp_track() -> None:
    streams = parse_pw_dump(load_json("pw-dump-mpd.json"))
    mpd = MpdStatus.from_mpd(
        {"state": "play", "volume": "100"},
        {
            "file": "http://192.0.2.10/track.flac",
            "title": "Track",
            "artist": "A",
        },
    )
    state = active_audio(streams, mpd, BluetoothState())
    assert state == AudioState(source="mpd", title="Track", artist="A")


def test_mpd_status_wins_over_its_stream() -> None:
    # Paused in mpd while PipeWire still drains the stream.
    streams = parse_pw_dump(load_json("pw-dump-mpd.json"))
    state = active_audio(
        streams, MpdStatus("pause", title="T"), BluetoothState()
    )
    assert state == AudioState()


def test_mpd_stream_counts_when_mpd_cannot_be_read() -> None:
    streams = parse_pw_dump(load_json("pw-dump-mpd.json"))
    assert active_audio(streams, None, BluetoothState()).source == "mpd"


def test_both_playing_shows_mpd_title() -> None:
    streams = parse_pw_dump(load_json("pw-dump-bluetooth.json"))
    mpd = MpdStatus("play", file="http://127.0.0.1:8123/api/tts_proxy/abc.mp3")
    state = active_audio(streams, mpd, BLUETOOTH)
    assert state.source == "bluetooth+mpd"
    assert state.title == "abc.mp3"
    assert state.device == "Pixel 8"


def test_radio_stream_name() -> None:
    mpd = MpdStatus.from_mpd(
        {"state": "play"}, {"file": "http://radio/stream", "name": "Radio X"}
    )
    state = active_audio([], mpd, BluetoothState())
    assert state.title == "Radio X"


def test_nothing_playing() -> None:
    assert active_audio(None, None, BluetoothState()) == AudioState()
    data = copy.deepcopy(load_json("pw-dump-bluetooth.json"))
    for obj in data:
        if obj["id"] == 71:
            obj["info"]["state"] = "idle"
    state = active_audio(parse_pw_dump(data), MpdStatus("stop"), BLUETOOTH)
    assert state.as_json() == {
        "source": "none",
        "title": "",
        "artist": "",
        "device": "",
        "media": "",
    }


def test_repeated_tags_are_joined() -> None:
    mpd = MpdStatus.from_mpd(
        {"state": "play"}, {"title": "T", "artist": ["A", "B"]}
    )
    assert mpd.artist == "A, B"
