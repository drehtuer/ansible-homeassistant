# Spec Delta

## Purpose

Provides the Docker engine and Compose that the Home Assistant and MQTT broker containers run on, configured so container logs cannot fill the disk.

## ADDED Requirements

### Requirement: Docker engine and Compose
The host SHALL have the Docker engine and the Compose plugin installed from the Ubuntu archive, with the Docker service enabled and running.

#### Scenario: Fresh host
- **WHEN** the docker playbook runs on a host without Docker
- **THEN** `docker compose version` succeeds and the `docker` service is active and enabled

### Requirement: Container logs are rotated
The Docker daemon SHALL rotate container logs with a configurable maximum size and file count, because the default log driver rotates nothing.

#### Scenario: Chatty container
- **WHEN** a container writes more log output than the configured maximum size times the file count
- **THEN** only the configured number of log files of at most the configured size are kept for it

### Requirement: Containers start after a reboot
Containers deployed by later roles SHALL be started automatically when the host boots.

#### Scenario: Power cut
- **WHEN** the host boots after losing power
- **THEN** every deployed container is running again without operator action

### Requirement: No user gets Docker access
No user account SHALL be added to the `docker` group; containers are managed only through Ansible with privilege escalation.

#### Scenario: Login user
- **WHEN** the operator runs `id` as the user created at first boot
- **THEN** the `docker` group is not listed
