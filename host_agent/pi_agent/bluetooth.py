"""Bluetooth device status from BlueZ's object tree.

Works on the result of ObjectManager.GetManagedObjects with the D-Bus
variants already unwrapped (``bluez.unwrap``), so it is plain data and
tested without D-Bus.
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

DEVICE = "org.bluez.Device1"
PLAYER = "org.bluez.MediaPlayer1"

ManagedObjects = Mapping[str, Mapping[str, Mapping[str, Any]]]


class Event(enum.Enum):
    """What a BlueZ signal means for the agent (``bluez.classify``)."""

    # bluetoothd or the adapter (re)appeared, or the adapter was powered
    # on: register the agent again, hide the adapter, close the window.
    APPEARED = "appeared"
    # bluetoothd or the adapter went away.
    GONE = "gone"
    # The adapter may have stopped being pairable or discoverable by
    # itself (BlueZ's timeout, or another client): check, and end the
    # window if so.
    ADAPTER_CLOSED = "adapter-closed"
    # Devices, connections or media players changed: refresh the state.
    CHANGED = "changed"


@dataclass(frozen=True)
class Device:
    """One device BlueZ knows on the adapter."""

    path: str
    address: str
    name: str
    paired: bool
    trusted: bool
    connected: bool

    def as_json(self) -> dict[str, str]:
        return {"name": self.name, "address": self.address}


@dataclass(frozen=True)
class Track:
    """What a phone reports over AVRCP (BlueZ MediaPlayer1)."""

    status: str = ""
    title: str = ""
    artist: str = ""
    album: str = ""


@dataclass(frozen=True)
class BluetoothState:
    devices: tuple[Device, ...] = ()
    # Device address -> the track its media player reports.
    tracks: Mapping[str, Track] = field(default_factory=dict)

    @property
    def paired(self) -> tuple[Device, ...]:
        return tuple(d for d in self.devices if d.paired)

    @property
    def connected(self) -> tuple[Device, ...]:
        return tuple(d for d in self.devices if d.connected and d.paired)

    def name_of(self, address: str) -> str:
        for device in self.devices:
            if device.address.upper() == address.upper():
                return device.name
        return address

    def as_json(self) -> dict[str, Any]:
        """The ``state/bluetooth`` document."""
        return {
            "paired": [d.as_json() for d in self.paired],
            "connected": [d.as_json() for d in self.connected],
        }


def parse_objects(
    objects: ManagedObjects, adapter_path: str
) -> BluetoothState:
    """Devices and media players below ``adapter_path``, sorted by name."""
    devices: list[Device] = []
    addresses: dict[str, str] = {}
    prefix = adapter_path.rstrip("/") + "/"
    for path, interfaces in objects.items():
        props = interfaces.get(DEVICE)
        if props is None or not path.startswith(prefix):
            continue
        address = str(props.get("Address", ""))
        # Alias is what the user sees (BlueZ falls back to Name itself);
        # a device that never sent a name shows its address.
        name = str(props.get("Alias") or props.get("Name") or address)
        devices.append(
            Device(
                path=path,
                address=address,
                name=name,
                paired=bool(props.get("Paired", False)),
                trusted=bool(props.get("Trusted", False)),
                connected=bool(props.get("Connected", False)),
            )
        )
        addresses[path] = address
    tracks: dict[str, Track] = {}
    for interfaces in objects.values():
        props = interfaces.get(PLAYER)
        if props is None:
            continue
        owner = addresses.get(str(props.get("Device", "")))
        if owner is None:
            continue
        track = props.get("Track") or {}
        tracks[owner] = Track(
            status=str(props.get("Status", "")),
            title=str(track.get("Title", "")),
            artist=str(track.get("Artist", "")),
            album=str(track.get("Album", "")),
        )
    devices.sort(key=lambda d: (d.name.casefold(), d.address))
    return BluetoothState(devices=tuple(devices), tracks=tracks)
