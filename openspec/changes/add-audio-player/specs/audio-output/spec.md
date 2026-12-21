# Spec Delta

## Purpose

Delivers all audio played on the Pi to the stereo through the HiFiBerry DAC+, mixing simultaneous sources in software.

## ADDED Requirements

### Requirement: HiFiBerry DAC+ is the only sound card
The HiFiBerry DAC+ SHALL be the host's only sound card; the on-board analogue output and HDMI audio SHALL be disabled. The device-tree overlay SHALL be a host variable so a different board revision can be supported without changing the role.

#### Scenario: After the audio playbook and a reboot
- **WHEN** the operator lists playback devices with `aplay -l`
- **THEN** only the HiFiBerry card is listed

### Requirement: Software mixing of all sources
Audio from Bluetooth, the UPnP renderer and Home Assistant SHALL be mixed in software before it reaches the sound card, so no source needs exclusive access to the card.

#### Scenario: Two sources at once
- **GIVEN** a phone is playing over Bluetooth
- **WHEN** Home Assistant plays an announcement
- **THEN** both are heard together on the stereo and the Bluetooth stream continues afterwards

### Requirement: Audio runs without a login
The audio services SHALL run as a dedicated unprivileged user and SHALL start at boot without anyone logging in.

#### Scenario: After a power cut
- **WHEN** the host boots and nobody logs in
- **THEN** the audio services are running and a paired phone can play

### Requirement: Output level suitable for a line input
The sound server's output volume and the card's hardware volume SHALL be set at a fixed level on deployment, so the stereo's own volume control sets the loudness and each source's volume control (phone, UPnP app, Home Assistant) changes only its own stream.

#### Scenario: Phone volume changed
- **WHEN** a phone lowers its Bluetooth volume
- **THEN** only the Bluetooth stream gets quieter; a simultaneous Home Assistant sound keeps its level
