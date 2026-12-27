# Design

## Context

Builds on `add-base-system`: Ubuntu Server 26.04 LTS, Docker from the
Ubuntu archive (shared `ansible-workstation` role) with log rotation, the
provisioning guards, the root file system on the USB disk. Home Assistant's
supported installation types are Home Assistant OS (whole device), Supervised
and Container; this host runs other services, so it is Container, which has
no add-on store and no Supervisor. The FRITZ!SmartHome and Philips Hue
integrations are built into Home Assistant Core and need only network
access to the FRITZ!Box and the Hue bridge.

## Goals / Non-Goals

**Goals:**
- Recreating either container, or rebuilding the host, never loses Home
  Assistant state that is on the disk.
- No unencrypted credentials in the repository (`add-keepass-secrets`).
- Leave room for the audio stack: Bluetooth, sound devices and D-Bus stay
  with the host.

**Non-Goals:**
- Automations and further integrations from Ansible, and changes to a
  dashboard that exists: they live in Home Assistant's `.storage` and are
  set up in the UI; a backup and restore change will cover rebuilds later.
- HTTPS or remote access from outside the home network.
- MQTT over TLS: devices connect on the home network or through the VPN.

## Decisions

### One Compose project per role, under /srv

```
/srv/homeassistant/compose.yaml   (role home_assistant, templated)
/srv/homeassistant/config/        (Home Assistant's /config, never templated)
/srv/homeassistant/media/         (Home Assistant's /media)
/srv/mosquitto/compose.yaml       (role mqtt_broker)
/srv/mosquitto/config/            (mosquitto.conf, passwd, acl)
/srv/mosquitto/data/              (persistence)
```

Deployed with `community.docker.docker_compose_v2` (pinned in
`requirements.yml`), which recreates a service only when its definition
changed. Alternative considered: one Compose project for both. Rejected:
separate roles and playbooks can then be run and reasoned about
independently, matching the one-role-per-capability layout.

### Home Assistant container

- Image `ghcr.io/home-assistant/home-assistant:<version>@sha256:<digest>`,
  set in the role's defaults with a `# renovate:` comment so a custom
  Renovate regex manager updates version and digest together.
- `network_mode: host`: needed for mDNS/zeroconf and SSDP discovery; ports
  are not published in host mode (port 8123 is HA's own listener).
- Not `privileged`, no `devices`, no `/run/dbus` mount. Without D-Bus Home
  Assistant's Bluetooth integration (part of `default_config`) cannot reach
  BlueZ, which is the intent: the adapter belongs to the audio player.
  Found on the Pi: it still detects `hci0` (Bluetooth sockets exist in the
  host's network namespace, which the container shares), creates a config
  entry for it and logs a failed scan every few seconds. The operator
  disables that entry at first start (`README.adoc`); the role never
  writes into `config/`. Rejected: dropping `NET_RAW` (breaks DHCP
  discovery) and a custom seccomp profile (too much for a log message).
- Volumes: `/srv/homeassistant/config:/config`,
  `/srv/homeassistant/media:/media`, `/etc/localtime:/etc/localtime:ro`;
  environment `TZ` from the host's time zone.
- `restart: unless-stopped`.
- `configuration.yaml` is created by Home Assistant on first start. The
  role creates only the directory (owner root, as the image runs as root),
  never files inside it.

Alternative considered: the linuxserver.io image. Rejected: the official
image is what Home Assistant documents and supports for Container installs.

### Mosquitto container

- Image `eclipse-mosquitto:<version>@sha256:<digest>`, Renovate-managed
  like Home Assistant's.
- `network_mode: host` with `listener 1883 127.0.0.1` and
  `listener_allow_anonymous true` in `mosquitto.conf`. Host networking means the
  listener binds the host's loopback directly, with no Docker port
  publishing and no iptables rules. Alternative considered: bridge network
  with `127.0.0.1:1883:1883` published. Equivalent reachability, but Home
  Assistant would then connect through Docker's proxy; host mode is simpler.
- `persistence true`, `persistence_location /mosquitto/data/`, mounted from
  `/srv/mosquitto/data`. The image runs Mosquitto as uid/gid 1883, so the
  role makes `data/` owned by 1883.
- `restart: unless-stopped`. A changed `mosquitto.conf` restarts the
  container.
- Devices on the home network (PCs with HASS.Agent) use a second listener,
  port 1884 on all IPv4 addresses, with a login each and an ACL that limits
  it to its own topics. Home Assistant and the host's services stay
  anonymous on loopback. Alternatives considered: one listener with logins
  for everyone (changes every local client for no gain); port 1883 on the
  Wi-Fi address (fails when the broker starts before the Wi-Fi is up).
- The role hashes the passwords itself (a filter plugin), with a salt derived
  from host and user name: `mosquitto_passwd` picks a random salt, so the file
  would change on every run.

### First-start setup through Home Assistant's API

`files/setup.py` makes the calls the first-start pages make: owner account,
core settings, MQTT, the MCP server, FRITZ!SmartHome when it has a password, and disabling
Bluetooth. It runs with `docker exec` in the container, which has aiohttp, so
the host needs no package; the settings go through stdin. It only adds what is
missing, and logs out at the end. Philips Hue is left to the UI: someone has
to press the bridge's button.

The energy dashboard is set up only while it is not configured. Each plug is a
grid connection of its own, because Home Assistant attaches prices to those
and not to devices.

The API's setup dialogs are not a stable interface: an update of Home
Assistant can add a required field. The run then fails naming the field, and
Home Assistant keeps running. Alternative considered: writing `.storage`
files. Rejected: they are private to Home Assistant and must not be changed
while it runs.

### Dashboards are created once, from a file

A dashboard is a YAML file in `files/dashboards/`, listed in
`home_assistant_dashboards`. `setup.py` creates it through the WebSocket API
if nothing is at its address, and never updates it: the UI owns it from then
on. The price is that a changed file needs the dashboard deleted first. The
entity IDs of ha-bambulab hold the printer's serial number and this
repository is public, so the file has a placeholder; `setup.py` finds the one
printer of the right model in the device and entity registries. With no such
printer, or several, it skips the dashboard with a note. Alternative
considered: a `mode: yaml` dashboard. Rejected: it needs `configuration.yaml`,
which the role never writes, and cannot be edited in the UI.

## Risks / Trade-offs

- [Pi 4 with 2 GB RAM] → Home Assistant Core uses a few hundred MB; the
  recorder's SQLite database lives on the USB disk. Memory is checked in
  the integration task; if tight, `recorder.purge_keep_days` is lowered in
  the UI.
- [Renovate is not set up for this repository yet] → `.github/renovate.json5`
  (added by `add-base-system`) gets the image managers here; enabling the Renovate app for the repository is a
  manual step noted in `README.adoc`. Until then, digests are bumped by
  hand.
- [Anonymous MQTT on loopback lets any local process publish] → Accepted:
  every process on the host is deployed by this repository; nothing else
  runs there.
- [Home Assistant needs an integration the Container install cannot
  provide (an add-on)] → Out of scope; add-ons are separate containers and
  would be a change of their own.

## Migration Plan

Run after `add-base-system` on the Pi: `mqtt_broker` then `home_assistant`
(or `site.yml`). Rollback: `docker compose down` in the role's directory;
`/srv/homeassistant/config` stays.
