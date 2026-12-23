# Spec Delta

## Purpose

Lets phones play audio on the Pi over Bluetooth, while only the operator decides when a new phone may pair.

## ADDED Requirements

### Requirement: A2DP audio sink
The Pi SHALL offer itself to paired devices as a Bluetooth A2DP audio sink under a configurable name, and audio received over A2DP SHALL play on the stereo.

#### Scenario: Paired phone plays music
- **GIVEN** a phone has been paired
- **WHEN** the phone connects and plays music
- **THEN** the music plays on the stereo

### Requirement: Audio-only profile
The Pi SHALL NOT offer itself as a headset or hands-free device, so phones never route calls or microphone audio to it.

#### Scenario: Profiles offered
- **WHEN** a phone reads the Bluetooth profiles the Pi offers
- **THEN** they include the audio sink and no headset or hands-free profile

### Requirement: Paired devices reconnect without action on the Pi
A device that has been paired SHALL be trusted, and SHALL be able to connect and play at any time, including after the Pi reboots, without the pairing window being open.

#### Scenario: Reconnect after reboot
- **GIVEN** a phone was paired before the Pi rebooted
- **WHEN** the phone selects the Pi as its audio output
- **THEN** it connects and plays without any action on the Pi

### Requirement: Hidden and not pairable by default
Outside the pairing window, the Pi SHALL NOT be discoverable and SHALL reject pairing requests from devices that are not already paired.

#### Scenario: Unknown device outside the window
- **GIVEN** the pairing window is closed
- **WHEN** an unpaired device scans for Bluetooth devices or tries to pair
- **THEN** it does not see the Pi and pairing fails

### Requirement: Time-limited pairing window
On request, the Pi SHALL become discoverable and pairable for a configurable time (default 120 seconds), accept pairing without a PIN during that time, and close the window automatically when the time expires.

#### Scenario: Pairing a new phone
- **GIVEN** the operator has opened the pairing window
- **WHEN** a new phone pairs with the Pi within the window
- **THEN** pairing succeeds, the phone is trusted, and it can play

#### Scenario: Window expires
- **GIVEN** the pairing window was opened
- **WHEN** the configured time has passed
- **THEN** the Pi is no longer discoverable or pairable

#### Scenario: Window opened again while open
- **GIVEN** the pairing window is open
- **WHEN** the operator opens it again
- **THEN** the window stays open for the full configured time from the second request

### Requirement: Window closes on restart
A pairing window SHALL NOT stay open across a restart of the Bluetooth services or the host; after a restart the Pi SHALL be hidden and not pairable.

#### Scenario: Reboot during the window
- **GIVEN** the pairing window is open
- **WHEN** the host reboots
- **THEN** after the reboot the Pi is not discoverable or pairable
