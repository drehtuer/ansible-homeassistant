# Spec Delta

## Purpose

Provides the MQTT broker through which Home Assistant and services on the host exchange commands and state, reachable only from the Pi itself so that it needs no credentials.

## ADDED Requirements

### Requirement: Broker runs as a container
An MQTT broker SHALL run as a Docker container from an image pinned by digest, and SHALL be started again automatically after a reboot or a crash.

#### Scenario: After a reboot
- **WHEN** the host boots
- **THEN** the broker accepts connections on the loopback address without operator action

### Requirement: Reachable from the host only
The broker SHALL listen on the loopback address only, so that Home Assistant (host network) and host services can connect and no other device on the network can.

#### Scenario: Local client
- **WHEN** a process on the Pi connects to `127.0.0.1:1883`
- **THEN** the connection is accepted without a user name or password

#### Scenario: Device on the LAN
- **WHEN** a device on the home network connects to port 1883 of the Pi
- **THEN** the connection is refused

### Requirement: No credentials stored
The broker SHALL accept anonymous clients on its loopback listener, and the repository SHALL contain no MQTT user names or passwords.

#### Scenario: Repository content
- **WHEN** the repository is searched for MQTT credentials
- **THEN** none are found

### Requirement: Retained messages survive a restart
The broker SHALL persist retained messages to a host directory, so that state published by host services, including Home Assistant discovery messages, is still available after the broker restarts.

#### Scenario: Broker restarted
- **GIVEN** a host service has published a retained message
- **WHEN** the broker container restarts
- **THEN** a client subscribing to that topic receives the retained message
