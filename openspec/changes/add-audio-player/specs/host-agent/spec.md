# Spec Delta

## Purpose

Connects the host to Home Assistant over the local MQTT broker: Home Assistant can open the Bluetooth pairing window and shows what the Pi is playing, which devices are paired, how the Pi is doing and which errors it logged.

## ADDED Requirements

### Requirement: Entities appear in Home Assistant automatically
The agent SHALL announce its entities through Home Assistant's MQTT discovery, grouped as one device named after the host, so they appear in Home Assistant without manual configuration once the MQTT integration is set up.

#### Scenario: First start
- **GIVEN** Home Assistant's MQTT integration is configured
- **WHEN** the agent starts for the first time
- **THEN** a device named after the host with the agent's button and sensors appears in Home Assistant

### Requirement: Availability is visible
The agent SHALL publish whether it is online, and Home Assistant SHALL show its entities as unavailable when the agent stops or loses its connection.

#### Scenario: Agent stopped
- **WHEN** the agent's service is stopped or crashes
- **THEN** the agent's entities show as unavailable in Home Assistant

### Requirement: Pairing window button
The agent SHALL provide a button that opens the Bluetooth pairing window, and a binary sensor that shows whether the window is open.

#### Scenario: Pairing from Home Assistant
- **WHEN** the operator presses the pairing button in Home Assistant
- **THEN** the pairing window opens and the binary sensor turns on, and turns off again when the window closes

### Requirement: Bluetooth device status
The agent SHALL publish the number of paired devices with their names and addresses as attributes, and the name of the currently connected device, or none.

#### Scenario: Phone connects
- **WHEN** a paired phone connects
- **THEN** the connected-device sensor shows the phone's name within a few seconds

### Requirement: Active audio stream
The agent SHALL publish which source is playing (Bluetooth, UPnP/Home Assistant player, or none) and, where the source provides it, the title and artist.

#### Scenario: UPnP playback
- **WHEN** a track sent over UPnP starts playing
- **THEN** the active-stream sensor shows the UPnP source with the track's title

### Requirement: Pi health
The agent SHALL publish at a configurable interval the CPU temperature, current and past throttling/undervoltage flags, memory use, root disk use, Wi-Fi signal strength and uptime.

#### Scenario: Undervoltage
- **WHEN** the Pi's firmware reports undervoltage
- **THEN** the undervoltage sensor turns on in Home Assistant

### Requirement: Recent errors
The agent SHALL publish the number of error-level journal entries since it started and the most recent entries (configurable count) with time, unit and message.

#### Scenario: Service failure
- **WHEN** an audio service logs an error
- **THEN** the error count increases and the entry appears in the sensor's attributes

### Requirement: Agent keeps running
The agent SHALL start at boot, SHALL reconnect when the broker restarts, and SHALL republish its discovery messages when Home Assistant restarts.

#### Scenario: Home Assistant restarted
- **WHEN** Home Assistant restarts
- **THEN** the agent's entities are available again without restarting the agent

### Requirement: Least privilege
The agent SHALL run as the unprivileged audio user, SHALL accept commands only from the local broker, and SHALL NOT expose any network port of its own.

#### Scenario: Process owner
- **WHEN** the operator lists the agent's process
- **THEN** it runs as the audio user and listens on no port
