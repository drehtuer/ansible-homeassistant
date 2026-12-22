"""BlueZ over D-Bus (python3-dbus-next): the pairing agent and the adapter.

* ``PairingAgent`` is exported on the system bus and registered as
  BlueZ's default agent with capability ``NoInputNoOutput``: phones pair
  without a PIN, and only if the gate allows it.
* ``Bluez`` sets the adapter's Pairable/Discoverable properties, reads
  the device tree and marks devices trusted.
* ``classify`` turns BlueZ's signals into the few events the agent acts
  on, so the agent never has to look at a D-Bus message.

No ``from __future__ import annotations`` here: dbus-next reads the D-Bus
type strings ('o', 's', ...) from the method annotations.
"""

import logging
from collections.abc import Callable, Iterable
from typing import Any

from dbus_next import DBusError, Message, MessageType, Variant
from dbus_next.service import ServiceInterface, method

from .bluetooth import DEVICE, PLAYER, Event
from .pairing import PairingGate

log = logging.getLogger(__name__)

BLUEZ = "org.bluez"
ADAPTER = "org.bluez.Adapter1"
AGENT = "org.bluez.Agent1"
AGENT_MANAGER = "org.bluez.AgentManager1"
TRANSPORT = "org.bluez.MediaTransport1"
PROPERTIES = "org.freedesktop.DBus.Properties"
OBJECT_MANAGER = "org.freedesktop.DBus.ObjectManager"
DBUS = "org.freedesktop.DBus"

AGENT_PATH = "/org/drehtuer/pi_agent/agent"
CAPABILITY = "NoInputNoOutput"
REJECTED = "org.bluez.Error.Rejected"
ALREADY_EXISTS = "org.bluez.Error.AlreadyExists"

# Signals the agent listens to. sender='org.bluez' follows the name to
# whichever process owns it, so the rules survive a bluetoothd restart.
MATCH_RULES = (
    f"type='signal',sender='{BLUEZ}',interface='{OBJECT_MANAGER}'",
    f"type='signal',sender='{BLUEZ}',interface='{PROPERTIES}',"
    "member='PropertiesChanged'",
    f"type='signal',sender='{DBUS}',interface='{DBUS}',"
    f"member='NameOwnerChanged',arg0='{BLUEZ}'",
)


def unwrap(value: Any) -> Any:
    """Plain Python data from D-Bus values: Variants replaced by values."""
    if isinstance(value, Variant):
        return unwrap(value.value)
    if isinstance(value, dict):
        return {key: unwrap(item) for key, item in value.items()}
    if isinstance(value, list):
        return [unwrap(item) for item in value]
    return value


class PairingAgent(ServiceInterface):
    """org.bluez.Agent1, answering through the pairing gate.

    BlueZ calls one of the Request*/Display* methods when a pairing needs
    the agent, and AuthorizeService when a device that is not trusted
    connects to a profile. Raising org.bluez.Error.Rejected refuses.
    """

    def __init__(
        self, gate: PairingGate, is_paired: Callable[[str], bool]
    ) -> None:
        super().__init__(AGENT)
        self._gate = gate
        self._is_paired = is_paired

    def _require_window(self, device: str) -> None:
        if not self._gate.allow_pairing(device):
            raise DBusError(REJECTED, "The pairing window is closed")

    # The D-Bus types are quoted strings on purpose (see the module
    # docstring); linters that "fix" quoted annotations break them.
    @method()
    def Release(self):
        log.info("BlueZ released the pairing agent")

    @method()
    def RequestPinCode(self, device: "o") -> "s":  # noqa: F821
        # Legacy (pre-2.1) devices: the conventional fixed PIN.
        self._require_window(device)
        return "0000"

    @method()
    def DisplayPinCode(self, device: "o", pincode: "s"):  # noqa: F821
        self._require_window(device)

    @method()
    def RequestPasskey(self, device: "o") -> "u":  # noqa: F821
        self._require_window(device)
        return 0

    @method()
    def DisplayPasskey(
        self,
        device: "o",  # noqa: F821
        passkey: "u",  # noqa: F821
        entered: "q",  # noqa: F821
    ):
        # Informational only, called while the remote side types; the
        # pairing itself was gated when it started.
        log.debug("Passkey for %s: %06d (%d typed)", device, passkey, entered)

    @method()
    def RequestConfirmation(self, device: "o", passkey: "u"):  # noqa: F821
        self._require_window(device)

    @method()
    def RequestAuthorization(self, device: "o"):  # noqa: F821
        self._require_window(device)

    @method()
    def AuthorizeService(self, device: "o", uuid: "s"):  # noqa: F821
        if not self._gate.allow_service(device, self._is_paired(device)):
            raise DBusError(REJECTED, "Device is not paired")

    @method()
    def Cancel(self):
        log.info("BlueZ cancelled a pairing request")


def classify(message: Message, adapter_path: str) -> Event | None:
    """The event a signal stands for, or None if it does not matter."""
    if message.message_type != MessageType.SIGNAL:
        return None
    body = message.body
    if message.interface == DBUS and message.member == "NameOwnerChanged":
        name, _old, new = body
        if name != BLUEZ:
            return None
        return Event.APPEARED if new else Event.GONE
    if message.interface == OBJECT_MANAGER:
        path, interfaces = body[0], body[1]
        if message.member == "InterfacesAdded":
            if path == adapter_path and ADAPTER in interfaces:
                return Event.APPEARED
            return Event.CHANGED
        if message.member == "InterfacesRemoved":
            if path == adapter_path and ADAPTER in interfaces:
                return Event.GONE
            return Event.CHANGED
        return None
    if (
        message.interface == PROPERTIES
        and message.member == "PropertiesChanged"
    ):
        interface, changed = body[0], unwrap(body[1])
        if interface == ADAPTER and message.path == adapter_path:
            # Powered on (after bluetoothd started, AutoEnable): only now
            # can the adapter be hidden, so the start-up work runs again.
            if changed.get("Powered") is True:
                return Event.APPEARED
            closed = changed.get("Discoverable") is False or (
                changed.get("Pairable") is False
            )
            return Event.ADAPTER_CLOSED if closed else None
        if interface in (DEVICE, PLAYER, TRANSPORT):
            return Event.CHANGED
    return None


class Bluez:
    """Calls on BlueZ for one adapter, over a connected dbus-next bus."""

    def __init__(self, bus: Any, adapter: str) -> None:
        self._bus = bus
        self.adapter_path = f"/org/bluez/{adapter}"

    async def _call(
        self,
        path: str,
        interface: str,
        member: str,
        signature: str = "",
        body: Iterable[Any] = (),
        destination: str = BLUEZ,
    ) -> Message:
        reply = await self._bus.call(
            Message(
                destination=destination,
                path=path,
                interface=interface,
                member=member,
                signature=signature,
                body=list(body),
            )
        )
        if reply is None:
            raise DBusError("org.freedesktop.DBus.Error.NoReply", member)
        if reply.message_type == MessageType.ERROR:
            text = reply.body[0] if reply.body else member
            raise DBusError(reply.error_name, str(text), reply=reply)
        return reply

    async def _set(
        self, path: str, interface: str, name: str, signature: str, value: Any
    ) -> None:
        await self._call(
            path,
            PROPERTIES,
            "Set",
            "ssv",
            [interface, name, Variant(signature, value)],
        )

    async def add_match_rules(self) -> None:
        """Subscribe to the signals ``classify`` understands."""
        for rule in MATCH_RULES:
            await self._call(
                "/org/freedesktop/DBus",
                DBUS,
                "AddMatch",
                "s",
                [rule],
                destination=DBUS,
            )

    async def register_agent(self) -> None:
        """Make the exported agent BlueZ's default agent.

        Registering again (the adapter came back, bluetoothd did not
        restart) is not an error.
        """
        try:
            await self._call(
                "/org/bluez",
                AGENT_MANAGER,
                "RegisterAgent",
                "os",
                [AGENT_PATH, CAPABILITY],
            )
        except DBusError as error:
            if error.type != ALREADY_EXISTS:
                raise
        await self._call(
            "/org/bluez",
            AGENT_MANAGER,
            "RequestDefaultAgent",
            "o",
            [AGENT_PATH],
        )
        log.info("Registered as BlueZ's default pairing agent")

    async def hide(self) -> None:
        """Not pairable, not discoverable: the state outside the window."""
        await self._set(self.adapter_path, ADAPTER, "Pairable", "b", False)
        await self._set(self.adapter_path, ADAPTER, "Discoverable", "b", False)

    async def show(self, seconds: int, restart: bool) -> None:
        """Pairable and discoverable for ``seconds``.

        BlueZ's own timeouts are set to the window as well, so the adapter
        closes even if the agent dies with the window open. BlueZ does not
        promise to restart its timer when a property is set to the value
        it already has, so an extended window hides the adapter first
        (``restart``).
        """
        await self._set(
            self.adapter_path, ADAPTER, "PairableTimeout", "u", seconds
        )
        await self._set(
            self.adapter_path, ADAPTER, "DiscoverableTimeout", "u", seconds
        )
        if restart:
            await self.hide()
        await self._set(self.adapter_path, ADAPTER, "Pairable", "b", True)
        await self._set(self.adapter_path, ADAPTER, "Discoverable", "b", True)

    async def managed_objects(self) -> dict[str, dict[str, dict[str, Any]]]:
        """BlueZ's whole object tree, as plain data."""
        reply = await self._call("/", OBJECT_MANAGER, "GetManagedObjects")
        return unwrap(reply.body[0])

    async def adapter_properties(self) -> dict[str, Any]:
        reply = await self._call(
            self.adapter_path, PROPERTIES, "GetAll", "s", [ADAPTER]
        )
        return unwrap(reply.body[0])

    async def trust(self, device_path: str) -> None:
        await self._set(device_path, DEVICE, "Trusted", "b", True)
        log.info("Trusted %s", device_path)
