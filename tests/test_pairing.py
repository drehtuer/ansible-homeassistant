"""The pairing window's timer and the gate in front of BlueZ's requests."""

from __future__ import annotations

from conftest import FakeClock
from pi_agent.pairing import PairingGate, PairingWindow, WindowEvent

PHONE = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_01"


def make(clock: FakeClock, duration: float = 120):
    events: list[WindowEvent] = []
    window = PairingWindow(duration, clock, events.append)
    return window, PairingGate(window), events


def test_closed_at_start(clock: FakeClock) -> None:
    window, _, events = make(clock)
    assert not window.is_open
    assert events == []


def test_opens_and_closes_after_the_duration(clock: FakeClock) -> None:
    window, _, events = make(clock)
    window.open()
    assert window.is_open
    assert events == [WindowEvent.OPENED]
    clock.advance(119.9)
    assert window.is_open
    clock.advance(0.1)
    assert not window.is_open
    assert events == [WindowEvent.OPENED, WindowEvent.CLOSED]


def test_opening_again_restarts_the_full_time(clock: FakeClock) -> None:
    window, _, events = make(clock)
    window.open()
    clock.advance(100)
    window.open()
    assert events == [WindowEvent.OPENED, WindowEvent.EXTENDED]
    # The first timer would have fired at 120.
    clock.advance(119)
    assert window.is_open
    clock.advance(1)
    assert not window.is_open
    assert events[-1] is WindowEvent.CLOSED
    assert events.count(WindowEvent.CLOSED) == 1
    assert clock.pending == []


def test_close_early(clock: FakeClock) -> None:
    window, _, events = make(clock)
    window.open()
    window.close()
    assert not window.is_open
    assert clock.pending == []
    # Closing a closed window is not an event.
    window.close()
    clock.advance(500)
    assert events == [WindowEvent.OPENED, WindowEvent.CLOSED]


def test_gate_rejects_pairing_outside_the_window(clock: FakeClock) -> None:
    _, gate, _ = make(clock)
    assert not gate.allow_pairing(PHONE)


def test_gate_accepts_pairing_inside_the_window(clock: FakeClock) -> None:
    window, gate, _ = make(clock)
    window.open()
    assert gate.allow_pairing(PHONE)
    clock.advance(120)
    assert not gate.allow_pairing(PHONE)


def test_service_authorization(clock: FakeClock) -> None:
    window, gate, _ = make(clock)
    # Paired devices reconnect at any time.
    assert gate.allow_service(PHONE, paired=True)
    assert not gate.allow_service(PHONE, paired=False)
    window.open()
    assert gate.allow_service(PHONE, paired=False)


def test_accepted_device_is_trusted_even_after_the_window(
    clock: FakeClock,
) -> None:
    window, gate, _ = make(clock)
    window.open()
    gate.allow_pairing(PHONE)
    window.close()
    # Not paired yet: nothing to trust.
    assert not gate.should_trust(PHONE, paired=False, trusted=False)
    assert gate.should_trust(PHONE, paired=True, trusted=False)
    # Only once.
    assert not gate.should_trust(PHONE, paired=True, trusted=False)


def test_device_paired_in_the_window_without_a_request_is_trusted(
    clock: FakeClock,
) -> None:
    # "Just Works": the kernel may accept without asking the agent.
    window, gate, _ = make(clock)
    window.open()
    assert gate.should_trust(PHONE, paired=True, trusted=False)


def test_device_paired_outside_the_window_is_not_trusted(
    clock: FakeClock,
) -> None:
    _, gate, _ = make(clock)
    assert not gate.should_trust(PHONE, paired=True, trusted=False)


def test_trusted_device_is_left_alone(clock: FakeClock) -> None:
    window, gate, _ = make(clock)
    window.open()
    assert not gate.should_trust(PHONE, paired=True, trusted=True)


def test_rejected_request_is_not_remembered(clock: FakeClock) -> None:
    window, gate, _ = make(clock)
    gate.allow_pairing(PHONE)
    window.open()
    window.close()
    assert not gate.should_trust(PHONE, paired=True, trusted=False)


def test_forget(clock: FakeClock) -> None:
    window, gate, _ = make(clock)
    window.open()
    gate.allow_pairing(PHONE)
    window.close()
    gate.forget(PHONE)
    assert not gate.should_trust(PHONE, paired=True, trusted=False)
