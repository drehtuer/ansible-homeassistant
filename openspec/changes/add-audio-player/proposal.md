# Proposal

## Why

The Pi drives a stereo through a HiFiBerry DAC+ (hardware revision 2.6,
RCA out) and should play what phones send it: over Bluetooth (A2DP) and
over UPnP/DLNA. Home Assistant should be able to play sounds on it too.
With no screen or keyboard on the Pi, pairing a new phone and checking what
is playing must be possible from Home Assistant.

## What Changes

- The HiFiBerry DAC+ is the only sound card; on-board and HDMI audio are
  off.
- A sound server mixes all sources in software, so a Bluetooth stream and
  a UPnP or Home Assistant stream can play at the same time.
- A Bluetooth A2DP sink: phones that were paired once reconnect and play
  without any action on the Pi. The Pi is hidden and refuses new pairings
  except during a time-limited pairing window.
- A UPnP/DLNA (and OpenHome) renderer built on upmpdcli with mpd as its
  player. Home Assistant can play URLs (announcements, radio) through the
  same mpd; such a sound may interrupt a UPnP stream, which is accepted.
- A host agent connects to the local MQTT broker and announces itself to
  Home Assistant through MQTT discovery: a button opens the pairing window;
  sensors show paired and connected Bluetooth devices, the active audio
  stream, Pi health (temperature, throttling/undervoltage, memory, disk,
  Wi-Fi signal) and recent errors from the system journal.
- Requires `add-base-system` and `add-home-assistant` (the MQTT broker).
- Out of scope: a separate status or log web UI (decided after Home
  Assistant's dashboards have been tried), removing paired devices from
  Home Assistant, and backups.

## Capabilities

### New Capabilities

- `audio-output`: the sound card, software mixing of all sources, and
  output to the stereo.
- `bluetooth-sink`: playing audio from phones over Bluetooth, and the
  pairing window that controls who can pair.
- `upnp-renderer`: the UPnP/DLNA/OpenHome renderer and the mpd player that
  Home Assistant also uses.
- `host-agent`: the MQTT bridge between the host and Home Assistant:
  commands it accepts and the status it publishes.

### Modified Capabilities

None.

## Impact

- `config.txt` changes on the boot partition (device-tree overlay) and a
  reboot; done by the `audio_output` role with a reboot handler.
- New unprivileged system user that owns the audio session (lingering
  systemd user services).
- New third-party APT source for upmpdcli (its author's Launchpad PPA,
  signing key pinned in the role).
- New Python program (the host agent) in the repository, with unit tests
  and a `pytest` entry in `pyproject.toml` and `invoke`.
- New roles `audio_output`, `bluetooth_sink`, `upnp_renderer`,
  `host_agent`, their playbooks, and `site.yml` entries after
  `home_assistant`.
- Verified on the Pi with a phone (Bluetooth and a UPnP control app) and the
  stereo connected.
