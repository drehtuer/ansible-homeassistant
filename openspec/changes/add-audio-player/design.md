# Design

## Context

Builds on `add-base-system` (Ubuntu Server 26.04 LTS arm64 with the
`linux-raspi` kernel, booting from USB, 5 GHz Wi-Fi) and `add-home-assistant` (Home Assistant in Docker with
host networking, Mosquitto on `127.0.0.1:1883` without credentials, Home
Assistant kept away from D-Bus and the Bluetooth adapter). The Pi 4's
on-board Bluetooth is the adapter; there is no screen, keyboard or
Ethernet in normal use.

```
user "player" (linger), systemd --user                       system
+-------------------------------------------------------+   +-----------+
| pipewire + wireplumber <--- A2DP (bluez5) <---------- |---| bluetoothd|
|      |                                                |   +-----+-----+
|      v  ALSA: HiFiBerry DAC+ --> RCA --> stereo       |         ^ D-Bus
|      ^                                                |         |
|  mpd (127.0.0.1:6600) <--- upmpdcli (UPnP/OpenHome)   |         |
|      ^                                                |         |
|  pi-agent  ---------------------------------------------------+
|      |  (pairing agent, status, journal, health)      |
+------|------------------------------------------------+
       v
  mosquitto 127.0.0.1:1883 <---> Home Assistant (MQTT + MPD + DLNA DMR)
```

## Goals / Non-Goals

**Goals:**
- Every audio component runs in one user session, so all of them reach the
  same PipeWire instance without system-wide PipeWire tricks.
- Everything comes from the Ubuntu archive except upmpdcli (its author's
  PPA) and the agent itself.
- The pairing gate holds even if parts of the stack misbehave.

**Non-Goals:**
- Multi-room or synchronized playback.
- Bluetooth codecs beyond what the archive's PipeWire supports out of the
  box; no extra codec packages (fdk-aac, LDAC) are added.
- Removing paired devices from Home Assistant (SSH + `bluetoothctl remove`
  for now).
- A status or log web UI beyond Home Assistant: deferred until Home
  Assistant's dashboards have been tried.
- Resuming UPnP playback after a Home Assistant sound.

## Decisions

### Sound card: `hifiberry-dacplus-std` by default

Since Linux 6.1.77 the DAC+ Standard (no on-board oscillator, Pi provides
the clock) uses the `hifiberry-dacplus-std` overlay; `hifiberry-dacplus`
is for boards with oscillators (Pro). The board's hardware revision 2.6 is
not named in HiFiBerry's material, so the overlay is the host variable
`hifiberry_overlay` (default `hifiberry-dacplus-std`), and the first audio
task verifies it with `aplay -l` before anything else is built on it.

Ubuntu's `linux-raspi` kernel carries the Raspberry Pi overlays, but some
sound drivers ship in `linux-modules-extra-raspi`. The role asserts that
`/boot/firmware/overlays/{{ hifiberry_overlay }}.dtbo` exists and installs
`linux-modules-extra-raspi` when the PCM512x codec module is not in the
base modules package.

`config.txt` (`/boot/firmware/config.txt`), section `[all]`:
`dtparam=audio=off`, `dtoverlay=vc4-kms-v3d,noaudio` (replacing the plain
line) and `dtoverlay={{ hifiberry_overlay }}`, kept in a marked block. A
change notifies a reboot handler that waits for the host to return. Every
run re-checks the block, so a package update that rewrites `config.txt` is
repaired by the next run.

### Dedicated user `player`

A system user `player` (not `audio`, which is an existing group) with
groups `audio`, `bluetooth` (BlueZ's D-Bus policy in Ubuntu lets it talk
to BlueZ)
and `systemd-journal` (for the agent's error reading). `loginctl
enable-linger player` starts its `systemd --user` at boot. User units are
managed with `ansible.builtin.systemd_service` (`scope: user`) via
`become_user: player` and `XDG_RUNTIME_DIR=/run/user/<uid>`.

Alternative considered: system-wide PipeWire. Rejected: unsupported upstream
and fights WirePlumber's per-user design.

### PipeWire + WirePlumber, headless

Packages: `pipewire`, `wireplumber`, `libspa-0.2-bluetooth`. Two
WirePlumber drop-ins in `~player/.config/wireplumber/wireplumber.conf.d/`:

- `monitor.bluez.seat-monitoring = disabled`: WirePlumber otherwise
  enables Bluetooth only while the user owns an active login seat, which a
  lingering headless user never does. This is the usual cause of "BT audio
  works only while someone is logged in".
- `bluez5.roles = [ a2dp_sink ]`: the Pi acts only as an A2DP sink; no
  HSP/HFP, so phones never route calls to it.

Volume: the ALSA card's `Digital` control is set to `alsa_digital_volume`
(default `0dB`) with `amixer`, read first so a re-run changes nothing, and
stored with `alsactl store`. The PipeWire sink volume is set to 100% once
with `wpctl` (WirePlumber remembers it). Phones' absolute volume (AVRCP)
then changes only their own stream node.

Alternative considered: bluez-alsa with ALSA `dmix`. Rejected in
exploration: manual codec and volume wiring, fixed-rate resampling.

### Bluetooth: BlueZ configured hidden; the agent is the pairing gate

`/etc/bluetooth/main.conf`: `Name = {{ bt_name }}`, `Class = 0x240414`
(audio/video, loudspeaker, audio service), `DiscoverableTimeout =
{{ bt_pairing_window }}`, `PairableTimeout = {{ bt_pairing_window }}`,
`AlwaysPairable = false`; `[Policy] AutoEnable = true`. Discoverable is off
after every bluetoothd start.

Pairing is gated in two places so neither alone must be perfect:

1. Adapter properties: the agent sets `Pairable = false` and
   `Discoverable = false` on start and whenever the adapter (re)appears,
   and sets both true only while the window is open. BlueZ's own timeouts
   close them even if the agent dies mid-window.
2. The agent registers itself as BlueZ's default pairing agent
   (`NoInputNoOutput`), accepts requests only while the window is open,
   rejects them otherwise, and marks a newly paired device `Trusted`.

`bluez` and `pi-bluetooth` (Ubuntu's helper that attaches the Pi's
UART-connected Bluetooth chip) are ensured installed, and the `bluetooth`
service enabled. The first Bluetooth task confirms `bluetoothctl list`
shows the adapter before anything else is built on it.

### Renderer: upmpdcli + mpd in the user session

mpd from the Ubuntu archive; the system `mpd.service` and `mpd.socket` are disabled and
masked. User unit `mpd.service` with `~player/.config/mpd/mpd.conf`:
`bind_to_address "127.0.0.1"`, `port "6600"`, one `audio_output` of type
`pipewire`, no `music_directory` (streams only), `state_file` for restarts.

upmpdcli from the author's Launchpad PPA (`jean-francois-dockes/upnpp1`):
the PPA's signing key is stored in the role (`files/`), as
`ansible-workstation`'s editor role does for its PPA, and the source is a
deb822 file with `Signed-By`. The system
`upmpdcli.service` is disabled; a user unit runs it with a templated
`upmpdcli.conf`: `friendlyname = {{ upnp_name }}`, `mpdhost = 127.0.0.1`,
`openhome = 1`, `upnpav = 1`, `upnpiface = wlan0` (never announce on the
rescue port). No media-server or streaming plugin packages are installed.

Home Assistant uses the same mpd through its MPD integration
(`127.0.0.1:6600`) for URLs and TTS, and may also add the renderer through
the DLNA Digital Media Renderer integration (discovered). Both are added in
the UI and documented in `README.adoc`.

Alternative considered: gmrender-resurrect. Rejected in exploration: no
OpenHome, weaker Home Assistant playback path.

### Host agent: `pi-agent`, asyncio Python on archive packages

Lives in the repository as a Python package (`host_agent/pi_agent/`) with
unit tests (`tests/`), deployed by the `host_agent` role to
`/opt/pi-agent` and run as user unit `pi-agent.service` with a templated
config file (topic prefix, pairing window seconds, health interval, error
count). Runtime dependencies are Ubuntu archive packages only: `python3-paho-mqtt`,
`python3-dbus-next` (BlueZ over D-Bus, asyncio), `python3-mpd`,
`python3-systemd` (journal). Health comes from `/sys` and `vcgencmd
get_throttled` (from whichever package provides `vcgencmd` on 26.04,
`libraspberrypi-bin` or `raspi-utils`); streams from `pw-dump` (JSON) and mpd status.

MQTT layout (prefix `pi-agent/<hostname>`):

```
<prefix>/availability            online | offline (retained, LWT)
<prefix>/cmd/pairing             any payload opens the window
<prefix>/state/pairing           ON | OFF
<prefix>/state/bluetooth         {"paired":[{"name","address"}],"connected":...}
<prefix>/state/audio             {"source":"bluetooth|mpd|none","title",...}
<prefix>/state/health            {"cpu_temp","undervoltage","throttled",...}
<prefix>/state/errors            {"count":n,"recent":[{"time","unit","msg"}]}
homeassistant/<component>/<hostname>/<object>/config   discovery (retained)
```

It subscribes to `homeassistant/status` and republishes discovery on
`online`. Unit tests cover discovery payloads, throttling-flag decoding,
the pairing-window timer and the request gate, with D-Bus and MQTT faked.

Alternative considered: shell scripts triggered by `mosquitto_sub`.
Rejected: BlueZ pairing agents must be long-running D-Bus services, and
status publishing needs state; a small tested program is simpler.

### Toolchain additions

`pytest` in the `dev` dependency group, `invoke test` running it, added to
the lint workflow's job.

## Risks / Trade-offs

- [Wrong overlay for revision 2.6] → Verified first with `aplay -l`; fall
  back to `hifiberry-dacplus` via `hifiberry_overlay`.
- [Raspberry Pi specifics on Ubuntu (overlay, codec module, Bluetooth
  helper) differ from Raspberry Pi OS guides] → Each is checked on the Pi
  as the first task of its group.
- [The PPA has no arm64 build for 26.04] → First upmpdcli task checks the
  PPA; fallback is the Ubuntu archive's `upmpdcli` if it carries one,
  otherwise stop and revisit (not a silent source switch).
- [An archive package the agent needs is missing in 26.04] → The agent
  task first checks `apt-cache policy` for each; a missing one is vendored
  in `/opt/pi-agent` from a pinned wheel, decided then.
- [Agent down while BlueZ is pairable] → Both properties are false after
  every bluetoothd start and BlueZ's timeouts close them; without a
  registered agent, BlueZ rejects pairing that needs an agent.
- [Bluetooth stutters on Wi-Fi] → Already mitigated by 5 GHz in
  `add-base-system`; the health sensor's Wi-Fi signal helps diagnose.
- [2 GB RAM] → PipeWire, mpd, upmpdcli and the agent need tens of MB;
  checked in the integration tasks.
- [Home Assistant sound stops UPnP music] → Accepted by the owner.

## Migration Plan

Run after `add-home-assistant`: `audio_output` (reboot) → `bluetooth_sink`
→ `upnp_renderer` → `host_agent`, or `site.yml`. Rollback per role:
disable the user units. The `config.txt` lines are reverted by hand over
the rescue port if the overlay keeps the host from booting cleanly; the
three lines are listed in `README.adoc` for that.
