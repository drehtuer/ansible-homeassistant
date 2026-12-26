# Spec Delta

## Purpose

Provides the MQTT broker through which Home Assistant and services on the host exchange commands and state without credentials, and to which devices on the home network can report with a login.

## ADDED Requirements

### Requirement: Broker runs as a container
An MQTT broker SHALL run as a Docker container from an image pinned by digest, and SHALL be started again automatically after a reboot or a crash.

#### Scenario: After a reboot
- **WHEN** the host boots
- **THEN** the broker accepts connections on the loopback address without operator action

### Requirement: Local clients without credentials
The broker SHALL accept anonymous clients on `127.0.0.1:1883`, for Home Assistant (host network) and host services, and SHALL NOT offer that port on any other address.

#### Scenario: Local client
- **WHEN** a process on the Pi connects to `127.0.0.1:1883`
- **THEN** the connection is accepted without a user name or password

#### Scenario: Device on the LAN
- **WHEN** a device on the home network connects to port 1883 of the Pi
- **THEN** the connection is refused

### Requirement: Network clients with a login
The broker SHALL accept devices on the home network on a separate port, with a user name and password only, and only while at least one device has a password configured.

#### Scenario: Valid login
- **GIVEN** a device is listed with a password
- **WHEN** it connects to the network port with that login
- **THEN** the connection is accepted

#### Scenario: No or wrong login
- **WHEN** a device connects to the network port anonymously or with a wrong password
- **THEN** the connection is refused

#### Scenario: No device configured
- **WHEN** no device has a password configured
- **THEN** the broker listens on the loopback address only

### Requirement: Network clients are confined to their own topics
A network client SHALL be able to read and write only the topics of the device it is named after.

#### Scenario: Another device's topic
- **WHEN** a network client publishes to the topic of another device or of a host service
- **THEN** the message is not delivered to anyone

### Requirement: No readable credentials stored
The repository SHALL contain MQTT passwords only vault-encrypted, and the host SHALL store them only as salted hashes.

#### Scenario: Repository content
- **WHEN** the repository is searched for MQTT passwords
- **THEN** only vaulted values are found

### Requirement: Retained messages survive a restart
The broker SHALL persist retained messages to a host directory, so that state published by host services, including Home Assistant discovery messages, is still available after the broker restarts.

#### Scenario: Broker restarted
- **GIVEN** a host service has published a retained message
- **WHEN** the broker container restarts
- **THEN** a client subscribing to that topic receives the retained message
