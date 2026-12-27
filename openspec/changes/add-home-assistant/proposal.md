# Proposal

## Why

The Pi's main job is home automation: Home Assistant controls the FRITZ!
smart-home power sockets (through the existing FRITZ!Box) and the Philips
Hue lights and plugs (through the existing Hue bridge), from a web UI on the
local network. The audio change (`add-audio-player`) also needs a message
channel between Home Assistant and the host, and an MQTT broker provides it
without giving the container access to the host or storing SSH keys.

## What Changes

- Home Assistant runs as a Docker container (Home Assistant "Container"
  installation) with host networking, reachable from the LAN on port 8123.
  Its configuration directory lives on the host's USB disk.
- A Mosquitto MQTT broker runs as a second container: on loopback without
  credentials, and on the home network for devices with a login.
- Both container images are pinned by digest; updates arrive as repository
  changes.
- Home Assistant does not use the Pi's Bluetooth adapter; the audio change
  owns it.
- Ansible does the first-start setup through Home Assistant's API: owner
  account, core settings, the MQTT and FRITZ!SmartHome integrations, and
  Bluetooth disabled. `README.adoc` documents what stays in the UI: Philips
  Hue, whose bridge needs a button press, and everything after that.
- Requires `add-base-system` (Docker, provisioning guards).
- Automatic encrypted backups of the Home Assistant configuration, on the Pi
  and on a WebDAV server, once a key and the server's login are vaulted.

## Capabilities

### New Capabilities

- `home-assistant`: the Home Assistant container: how it runs, where its
  state lives, how it is reached, and which host resources it may use.
- `mqtt-broker`: the local MQTT broker shared by Home Assistant and host
  services, and who can reach it.

### Modified Capabilities

None.

## Impact

- New roles `home_assistant` and `mqtt_broker`, playbooks
  `playbooks/home_assistant.yml` and `playbooks/mqtt_broker.yml`, added to
  `playbooks/site.yml` after `docker`.
- New host directories under `/srv` (on the USB disk).
- `.github/renovate.json5` (from `add-base-system`) extended so image digests are
  updated by pull request, as in the owner's other repositories.
- Verified on the Pi: the web UI from a LAN device, discovery of the
  FRITZ!Box and the Hue bridge, and a round trip through MQTT.
