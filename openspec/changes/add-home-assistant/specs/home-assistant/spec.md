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

### Requirement: Media persists on the host
Home Assistant's media directory SHALL be a host directory on the USB disk.

#### Scenario: Container recreated
- **GIVEN** a file was uploaded to Home Assistant's local media
- **WHEN** the container is recreated
- **THEN** the file is still there

### Requirement: Playbook does not overwrite UI-managed state
The playbook SHALL NOT create, modify or delete files that Home Assistant manages through its UI, including its `.storage` directory, its database and `configuration.yaml` after the first start.

#### Scenario: Re-run after configuring integrations
- **GIVEN** the operator has added integrations in the UI
- **WHEN** the playbook runs again
- **THEN** the integrations and their settings are unchanged

### Requirement: First-start setup by the playbook
When an owner password is configured, the playbook SHALL create the owner account, apply the core settings, add the MQTT integration, add FRITZ!SmartHome if its password is configured, and disable the Bluetooth integration, all through Home Assistant's API. It SHALL add only what is missing and SHALL NOT print a credential.

#### Scenario: New host
- **GIVEN** Home Assistant has never been set up
- **WHEN** the playbook runs
- **THEN** the owner can log in with the configured password and MQTT is connected

#### Scenario: Second run
- **WHEN** the playbook runs again
- **THEN** it reports `changed=0`

#### Scenario: Password changed in the UI
- **GIVEN** the owner's password no longer matches the configured one
- **WHEN** the playbook runs
- **THEN** it fails saying so, and changes nothing

### Requirement: MCP server for AI assistants
Unless turned off, the playbook SHALL add Home Assistant's MCP server, which SHALL refuse requests without a valid access token.

#### Scenario: Assistant with a token
- **WHEN** an MCP client connects to `/api/mcp` with an administrator's access token
- **THEN** it can list Home Assistant's tools

#### Scenario: Without a token
- **WHEN** a request to `/api/mcp` carries no token
- **THEN** it is refused with HTTP 401

### Requirement: Marketplace integrations
The playbook SHALL install the integrations listed in `home_assistant_marketplace` that are missing and restart Home Assistant to load them. It SHALL NOT accept the Marketplace's warning on the owner's behalf, and SHALL NOT update or remove integrations.

#### Scenario: Integration missing
- **GIVEN** the owner accepted the Marketplace's warning
- **WHEN** the playbook runs with an integration that is not installed
- **THEN** it is installed and Home Assistant is restarted once

#### Scenario: Warning not accepted
- **WHEN** the owner has not accepted the warning
- **THEN** nothing is installed and the playbook says what to do

### Requirement: Energy dashboard with prices
When `home_assistant_electricity` is set and the energy dashboard has no source or device, the playbook SHALL configure it with the listed meters, the price per kWh and the base price. It SHALL NOT change an energy dashboard that is configured.

#### Scenario: New host
- **WHEN** the playbook runs and the energy dashboard is not configured
- **THEN** each meter has a cost at the configured price, and the base price is counted as a separate cost

#### Scenario: Price changed in the UI
- **GIVEN** the operator changed a price in the UI
- **WHEN** the playbook runs again
- **THEN** the price is unchanged and the run reports `changed=0`

### Requirement: Dashboards from the repository
The playbook SHALL create the dashboards listed in `home_assistant_dashboards` that are missing, through Home Assistant's API. It SHALL NOT change or remove a dashboard that exists, and the repository SHALL NOT hold a device's serial number.

#### Scenario: Dashboard missing
- **WHEN** the playbook runs and no dashboard has the configured URL path
- **THEN** the dashboard is in the sidebar with the configured content

#### Scenario: Dashboard edited in the UI
- **GIVEN** the operator changed the dashboard in the UI
- **WHEN** the playbook runs again
- **THEN** the dashboard is unchanged and the run reports `changed=0`

#### Scenario: Dashboard of a printer
- **GIVEN** the printer has been added to Home Assistant
- **WHEN** the playbook creates the printer's dashboard
- **THEN** the dashboard has that printer's entities

#### Scenario: No printer yet
- **WHEN** the printer has not been added to Home Assistant
- **THEN** the dashboard is skipped, the playbook says why, and the run succeeds

### Requirement: Automatic backups
When a backup key, a WebDAV address and its password are configured and Home Assistant has no automatic backups set up, the playbook SHALL turn on daily encrypted backups, with history, to the Pi and to the WebDAV server. It SHALL NOT change automatic backups that are set up, and SHALL NOT print the key.

#### Scenario: Backups not set up
- **WHEN** the playbook runs with all three values configured
- **THEN** a daily backup is scheduled and is stored in both places

#### Scenario: Backups set up before
- **GIVEN** automatic backups are set up
- **WHEN** the playbook runs again
- **THEN** their settings are unchanged, the run reports `changed=0`, and a key that differs from the configured one is reported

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
