"""Parsing BlueZ's object tree into the Bluetooth state."""

from __future__ import annotations

from pi_agent.bluetooth import BluetoothState, Track, parse_objects

ADAPTER = "/org/bluez/hci0"
PHONE = f"{ADAPTER}/dev_AA_BB_CC_DD_EE_01"
TABLET = f"{ADAPTER}/dev_AA_BB_CC_DD_EE_02"
STRANGER = f"{ADAPTER}/dev_AA_BB_CC_DD_EE_03"

OBJECTS = {
    "/org/bluez": {"org.bluez.AgentManager1": {}},
    ADAPTER: {"org.bluez.Adapter1": {"Address": "DC:A6:32:00:00:00"}},
    PHONE: {
        "org.bluez.Device1": {
            "Address": "AA:BB:CC:DD:EE:01",
            "Name": "Pixel 8",
            "Alias": "Pixel 8",
            "Paired": True,
            "Trusted": True,
            "Connected": True,
        },
        "org.bluez.MediaControl1": {"Connected": True},
    },
    f"{PHONE}/player0": {
        "org.bluez.MediaPlayer1": {
            "Device": PHONE,
            "Status": "playing",
            "Track": {"Title": "Song", "Artist": "Band", "Album": "LP"},
        }
    },
    TABLET: {
        "org.bluez.Device1": {
            "Address": "AA:BB:CC:DD:EE:02",
            "Alias": "iPad",
            "Paired": True,
            "Trusted": True,
            "Connected": False,
        }
    },
    # Seen in a scan, never paired: not part of the state.
    STRANGER: {
        "org.bluez.Device1": {
            "Address": "AA:BB:CC:DD:EE:03",
            "Paired": False,
            "Connected": True,
        }
    },
    # Another adapter's device.
    "/org/bluez/hci1/dev_AA_BB_CC_DD_EE_04": {
        "org.bluez.Device1": {"Address": "AA:BB:CC:DD:EE:04", "Paired": True}
    },
}


def test_paired_and_connected() -> None:
    state = parse_objects(OBJECTS, ADAPTER)
    assert state.as_json() == {
        "paired": [
            {"name": "iPad", "address": "AA:BB:CC:DD:EE:02"},
            {"name": "Pixel 8", "address": "AA:BB:CC:DD:EE:01"},
        ],
        "connected": [{"name": "Pixel 8", "address": "AA:BB:CC:DD:EE:01"}],
    }


def test_unpaired_devices_are_kept_for_trust_decisions() -> None:
    state = parse_objects(OBJECTS, ADAPTER)
    stranger = [d for d in state.devices if d.path == STRANGER]
    assert stranger and not stranger[0].paired
    # A device without a name shows its address.
    assert stranger[0].name == "AA:BB:CC:DD:EE:03"


def test_tracks_by_address() -> None:
    state = parse_objects(OBJECTS, ADAPTER)
    assert state.tracks == {
        "AA:BB:CC:DD:EE:01": Track("playing", "Song", "Band", "LP")
    }


def test_name_of() -> None:
    state = parse_objects(OBJECTS, ADAPTER)
    assert state.name_of("aa:bb:cc:dd:ee:02") == "iPad"
    assert state.name_of("00:00:00:00:00:00") == "00:00:00:00:00:00"


def test_empty() -> None:
    assert parse_objects({}, ADAPTER) == BluetoothState()
    assert BluetoothState().as_json() == {"paired": [], "connected": []}


def test_alias_wins_over_name() -> None:
    objects = {
        PHONE: {
            "org.bluez.Device1": {
                "Address": "AA:BB:CC:DD:EE:01",
                "Name": "SM-G991B",
                "Alias": "Kitchen phone",
                "Paired": True,
            }
        }
    }
    (device,) = parse_objects(objects, ADAPTER).paired
    assert device.name == "Kitchen phone"
