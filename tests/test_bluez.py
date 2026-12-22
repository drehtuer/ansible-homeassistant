"""The BlueZ glue with dbus-next's own types and a fake bus.

dbus-next is the version Ubuntu 26.04 ships (pinned in pyproject.toml),
so the agent interface's D-Bus signatures are checked by the library
that exports them on the Pi. No bus is connected.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from conftest import FakeClock
from dbus_next import DBusError, Message, MessageType, Variant
from pi_agent.bluetooth import Event
from pi_agent.bluez import (
    AGENT_PATH,
    MATCH_RULES,
    REJECTED,
    Bluez,
    PairingAgent,
    classify,
    unwrap,
)
from pi_agent.pairing import PairingGate, PairingWindow

ADAPTER = "/org/bluez/hci0"
PHONE = f"{ADAPTER}/dev_AA_BB_CC_DD_EE_01"


def make_agent(clock: FakeClock, paired: set[str] | None = None):
    window = PairingWindow(120, clock, lambda event: None)
    gate = PairingGate(window)
    agent = PairingAgent(gate, lambda path: path in (paired or set()))
    return window, gate, agent


def methods(agent: PairingAgent) -> dict[str, Any]:
    return {m.name: m for m in agent.__class__._get_methods(agent)}


def call(agent: PairingAgent, member: str, *args: Any) -> Any:
    """Call a method the way dbus-next does: its decorator drops results."""
    return methods(agent)[member].fn(agent, *args)


def test_agent_interface_signatures(clock: FakeClock) -> None:
    # The signatures BlueZ's org.bluez.Agent1 documentation gives.
    _, _, agent = make_agent(clock)
    found = {
        name: (m.in_signature, m.out_signature)
        for name, m in methods(agent).items()
    }
    assert found == {
        "Release": ("", ""),
        "RequestPinCode": ("o", "s"),
        "DisplayPinCode": ("os", ""),
        "RequestPasskey": ("o", "u"),
        "DisplayPasskey": ("ouq", ""),
        "RequestConfirmation": ("ou", ""),
        "RequestAuthorization": ("o", ""),
        "AuthorizeService": ("os", ""),
        "Cancel": ("", ""),
    }
    assert agent.name == "org.bluez.Agent1"


@pytest.mark.parametrize(
    ("member", "args"),
    [
        ("RequestPinCode", (PHONE,)),
        ("DisplayPinCode", (PHONE, "1234")),
        ("RequestPasskey", (PHONE,)),
        ("RequestConfirmation", (PHONE, 123456)),
        ("RequestAuthorization", (PHONE,)),
    ],
)
def test_pairing_requests_are_gated(
    clock: FakeClock, member: str, args: tuple
) -> None:
    window, _, agent = make_agent(clock)
    with pytest.raises(DBusError) as error:
        call(agent, member, *args)
    assert error.value.type == REJECTED
    window.open()
    call(agent, member, *args)
    clock.advance(120)
    with pytest.raises(DBusError):
        call(agent, member, *args)


def test_pin_and_passkey_answers(clock: FakeClock) -> None:
    window, gate, agent = make_agent(clock)
    window.open()
    assert call(agent, "RequestPinCode", PHONE) == "0000"
    assert call(agent, "RequestPasskey", PHONE) == 0
    # Accepted requests are trusted once paired.
    window.close()
    assert gate.should_trust(PHONE, paired=True, trusted=False)


def test_authorize_service(clock: FakeClock) -> None:
    window, _, agent = make_agent(clock, paired={PHONE})
    uuid = "0000110d-0000-1000-8000-00805f9b34fb"  # A2DP
    call(agent, "AuthorizeService", PHONE, uuid)
    stranger = f"{ADAPTER}/dev_AA_BB_CC_DD_EE_09"
    with pytest.raises(DBusError):
        call(agent, "AuthorizeService", stranger, uuid)
    window.open()
    call(agent, "AuthorizeService", stranger, uuid)


def test_informational_methods_never_fail(clock: FakeClock) -> None:
    _, _, agent = make_agent(clock)
    call(agent, "DisplayPasskey", PHONE, 123456, 2)
    call(agent, "Cancel")
    call(agent, "Release")


def test_unwrap() -> None:
    value = {
        "a": Variant("b", True),
        "b": Variant("a{sv}", {"Title": Variant("s", "x")}),
        "c": [Variant("s", "y")],
    }
    assert unwrap(value) == {"a": True, "b": {"Title": "x"}, "c": ["y"]}


# --- Signals ---------------------------------------------------------


def signal(
    path: str, interface: str, member: str, signature: str, body: list
) -> Message:
    return Message.new_signal(path, interface, member, signature, body)


def props_changed(path: str, interface: str, changed: dict) -> Message:
    return signal(
        path,
        "org.freedesktop.DBus.Properties",
        "PropertiesChanged",
        "sa{sv}as",
        [interface, changed, []],
    )


@pytest.mark.parametrize(
    ("message", "event"),
    [
        (
            signal(
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "NameOwnerChanged",
                "sss",
                ["org.bluez", "", ":1.42"],
            ),
            Event.APPEARED,
        ),
        (
            signal(
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "NameOwnerChanged",
                "sss",
                ["org.bluez", ":1.42", ""],
            ),
            Event.GONE,
        ),
        (
            signal(
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "NameOwnerChanged",
                "sss",
                ["org.example", "", ":1.9"],
            ),
            None,
        ),
        (
            signal(
                "/",
                "org.freedesktop.DBus.ObjectManager",
                "InterfacesAdded",
                "oa{sa{sv}}",
                [ADAPTER, {"org.bluez.Adapter1": {}}],
            ),
            Event.APPEARED,
        ),
        (
            signal(
                "/",
                "org.freedesktop.DBus.ObjectManager",
                "InterfacesAdded",
                "oa{sa{sv}}",
                [PHONE, {"org.bluez.Device1": {}}],
            ),
            Event.CHANGED,
        ),
        (
            signal(
                "/",
                "org.freedesktop.DBus.ObjectManager",
                "InterfacesRemoved",
                "oas",
                [ADAPTER, ["org.bluez.Adapter1"]],
            ),
            Event.GONE,
        ),
        (
            signal(
                "/",
                "org.freedesktop.DBus.ObjectManager",
                "InterfacesRemoved",
                "oas",
                [PHONE, ["org.bluez.Device1"]],
            ),
            Event.CHANGED,
        ),
        (
            props_changed(
                ADAPTER,
                "org.bluez.Adapter1",
                {"Discoverable": Variant("b", False)},
            ),
            Event.ADAPTER_CLOSED,
        ),
        (
            props_changed(
                ADAPTER,
                "org.bluez.Adapter1",
                {"Pairable": Variant("b", False)},
            ),
            Event.ADAPTER_CLOSED,
        ),
        (
            props_changed(
                ADAPTER,
                "org.bluez.Adapter1",
                {"Discoverable": Variant("b", True)},
            ),
            None,
        ),
        (
            props_changed(
                ADAPTER, "org.bluez.Adapter1", {"Powered": Variant("b", True)}
            ),
            Event.APPEARED,
        ),
        (
            props_changed(
                ADAPTER, "org.bluez.Adapter1", {"Powered": Variant("b", False)}
            ),
            None,
        ),
        (
            props_changed(
                "/org/bluez/hci1",
                "org.bluez.Adapter1",
                {"Discoverable": Variant("b", False)},
            ),
            None,
        ),
        (
            props_changed(
                PHONE, "org.bluez.Device1", {"Connected": Variant("b", True)}
            ),
            Event.CHANGED,
        ),
        (
            props_changed(
                f"{PHONE}/player0",
                "org.bluez.MediaPlayer1",
                {"Status": Variant("s", "playing")},
            ),
            Event.CHANGED,
        ),
        (
            props_changed(
                f"{PHONE}/fd0",
                "org.bluez.MediaTransport1",
                {"State": Variant("s", "active")},
            ),
            Event.CHANGED,
        ),
        (
            props_changed(
                PHONE, "org.bluez.Battery1", {"Percentage": Variant("y", 50)}
            ),
            None,
        ),
    ],
)
def test_classify(message: Message, event: Event | None) -> None:
    assert classify(message, ADAPTER) is event


def test_classify_ignores_method_calls() -> None:
    message = Message(
        destination="org.bluez",
        path=AGENT_PATH,
        interface="org.bluez.Agent1",
        member="Cancel",
    )
    assert classify(message, ADAPTER) is None


# --- Calls -----------------------------------------------------------


class FakeBus:
    def __init__(self, replies: dict[str, Any] | None = None) -> None:
        self.sent: list[Message] = []
        self.replies = replies or {}
        self.error: str | None = None

    async def call(self, message: Message) -> Message:
        # A connected bus numbers every message it sends.
        message.serial = len(self.sent) + 1
        self.sent.append(message)
        if self.error:
            return Message.new_error(message, self.error, "nope")
        body = self.replies.get(message.member)
        if body is None:
            return Message.new_method_return(message)
        signature, values = body
        return Message.new_method_return(message, signature, values)

    def sets(self) -> list[tuple[str, str, Any]]:
        return [
            (m.path, m.body[1], m.body[2].value)
            for m in self.sent
            if m.member == "Set"
        ]


def test_hide() -> None:
    bus = FakeBus()
    asyncio.run(Bluez(bus, "hci0").hide())
    assert bus.sets() == [
        (ADAPTER, "Pairable", False),
        (ADAPTER, "Discoverable", False),
    ]
    message = bus.sent[0]
    assert message.destination == "org.bluez"
    assert message.interface == "org.freedesktop.DBus.Properties"
    assert message.signature == "ssv"
    assert message.body[0] == "org.bluez.Adapter1"
    assert message.body[2].signature == "b"


def test_show_sets_bluez_timeouts_first() -> None:
    bus = FakeBus()
    asyncio.run(Bluez(bus, "hci0").show(120, restart=False))
    assert bus.sets() == [
        (ADAPTER, "PairableTimeout", 120),
        (ADAPTER, "DiscoverableTimeout", 120),
        (ADAPTER, "Pairable", True),
        (ADAPTER, "Discoverable", True),
    ]
    assert bus.sent[0].body[2].signature == "u"


def test_show_restart_hides_first() -> None:
    bus = FakeBus()
    asyncio.run(Bluez(bus, "hci0").show(60, restart=True))
    assert [name for _, name, _ in bus.sets()] == [
        "PairableTimeout",
        "DiscoverableTimeout",
        "Pairable",
        "Discoverable",
        "Pairable",
        "Discoverable",
    ]
    assert [value for _, _, value in bus.sets()][2:] == [
        False,
        False,
        True,
        True,
    ]


def test_register_agent() -> None:
    bus = FakeBus()
    asyncio.run(Bluez(bus, "hci0").register_agent())
    assert [(m.member, m.body) for m in bus.sent] == [
        ("RegisterAgent", [AGENT_PATH, "NoInputNoOutput"]),
        ("RequestDefaultAgent", [AGENT_PATH]),
    ]
    assert all(m.path == "/org/bluez" for m in bus.sent)


def test_add_match_rules() -> None:
    bus = FakeBus()
    asyncio.run(Bluez(bus, "hci0").add_match_rules())
    assert [m.body[0] for m in bus.sent] == list(MATCH_RULES)
    assert all(m.destination == "org.freedesktop.DBus" for m in bus.sent)


def test_managed_objects_are_unwrapped() -> None:
    tree = {
        PHONE: {
            "org.bluez.Device1": {
                "Address": Variant("s", "AA:BB:CC:DD:EE:01"),
                "Paired": Variant("b", True),
            }
        }
    }
    bus = FakeBus({"GetManagedObjects": ("a{oa{sa{sv}}}", [tree])})
    objects = asyncio.run(Bluez(bus, "hci0").managed_objects())
    assert objects == {
        PHONE: {
            "org.bluez.Device1": {
                "Address": "AA:BB:CC:DD:EE:01",
                "Paired": True,
            }
        }
    }
    assert bus.sent[0].path == "/"


def test_adapter_properties() -> None:
    props = {
        "Discoverable": Variant("b", True),
        "Pairable": Variant("b", False),
    }
    bus = FakeBus({"GetAll": ("a{sv}", [props])})
    result = asyncio.run(Bluez(bus, "hci0").adapter_properties())
    assert result == {"Discoverable": True, "Pairable": False}
    assert bus.sent[0].body == ["org.bluez.Adapter1"]


def test_trust() -> None:
    bus = FakeBus()
    asyncio.run(Bluez(bus, "hci0").trust(PHONE))
    assert bus.sets() == [(PHONE, "Trusted", True)]
    assert bus.sent[0].body[0] == "org.bluez.Device1"


def test_errors_are_raised() -> None:
    bus = FakeBus()
    bus.error = "org.bluez.Error.NotReady"
    with pytest.raises(DBusError) as error:
        asyncio.run(Bluez(bus, "hci0").hide())
    assert error.value.type == "org.bluez.Error.NotReady"
    assert bus.sent[0].message_type == MessageType.METHOD_CALL


def test_register_agent_again_is_fine() -> None:
    bus = FakeBus()
    bus.error = "org.bluez.Error.AlreadyExists"
    with pytest.raises(DBusError):
        # The default-agent request fails too in this fake; what matters
        # is that AlreadyExists from RegisterAgent was not the error.
        asyncio.run(Bluez(bus, "hci0").register_agent())
    assert [m.member for m in bus.sent] == [
        "RegisterAgent",
        "RequestDefaultAgent",
    ]
