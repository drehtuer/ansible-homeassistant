# Spec Delta

## Purpose

Runs Home Assistant on the Pi as a container that controls the FRITZ! and Philips Hue devices on the home network, served to the LAN through its web UI.

## ADDED Requirements

### Requirement: Home Assistant runs as a container
Home Assistant SHALL run as a Docker container from the official image, pinned by digest, and SHALL be started again automatically after a reboot or a crash.

#### Scenario: After a reboot
- **WHEN** the host boots
- **THEN** the Home Assistant container is running without operator action

#### Scenario: Image update
- **WHEN** the pinned digest changes in the repository and the playbook runs
- **THEN** the container is recreated from the new image and keeps its configuration

### Requirement: Web UI on the local network
The Home Assistant web UI SHALL be reachable from devices on the home LAN at `http://<hostname>.local:8123`.

#### Scenario: Phone on the home Wi-Fi
- **WHEN** a phone on the home network opens `http://<hostname>.local:8123`
- **THEN** the Home Assistant login page or onboarding page loads

### Requirement: Discovery on the home network
The container SHALL share the host's network stack so that Home Assistant can discover devices through mDNS/zeroconf and SSDP, including the FRITZ!Box and the Philips Hue bridge.

#### Scenario: Adding integrations
- **WHEN** the operator opens the integrations page after onboarding
- **THEN** the FRITZ!Box and the Hue bridge are offered as discovered devices

### Requirement: Configuration persists on the host
Home Assistant's configuration directory SHALL be a host directory on the USB disk, so that recreating the container keeps onboarding, integrations, history and dashboards.

#### Scenario: Container recreated
- **WHEN** the container is removed and the playbook runs again
- **THEN** Home Assistant starts with the same users, integrations and dashboards as before

### Requirement: Playbook does not overwrite UI-managed state
The playbook SHALL NOT create, modify or delete files that Home Assistant manages through its UI, including its `.storage` directory, its database and `configuration.yaml` after the first start.

#### Scenario: Re-run after configuring integrations
- **GIVEN** the operator has added integrations in the UI
- **WHEN** the playbook runs again
- **THEN** the integrations and their settings are unchanged

### Requirement: Least host access
The container SHALL NOT run privileged and SHALL NOT be given access to host devices, the host's D-Bus or the Bluetooth adapter; the Bluetooth adapter belongs to the audio player.

#### Scenario: Bluetooth integration
- **WHEN** Home Assistant starts
- **THEN** it cannot use or claim the host's Bluetooth adapter, and the Bluetooth integration entry it creates for the adapter is disabled at first start

### Requirement: Host time zone
The container SHALL use the host's time zone, so automations and history use local time.

#### Scenario: Time shown in the UI
- **WHEN** the operator compares the time in Home Assistant with `date` on the host
- **THEN** both show the same local time
