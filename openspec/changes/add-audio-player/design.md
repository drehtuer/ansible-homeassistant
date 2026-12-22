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
`audio_output_hifiberry_overlay` (default `hifiberry-dacplus-std`), and the
first audio task verifies it with `aplay -l` before anything else is built
on it.

Found on the first Pi (Ubuntu 26.04, kernel `7.0.0-1017-raspi`): Ubuntu
boots through piboot-try (`os_prefix=current/`), so the overlays are in
`/boot/firmware/current/overlays/`, where `hifiberry-dacplus-std.dtbo`
exists; `config.txt` itself stays at `/boot/firmware/config.txt`. The
PCM512x codec module (`snd_soc_pcm512x_i2c`) ships in the kernel's base
`linux-modules-*-raspi` package, and `linux-modules-extra-raspi` does not
exist on 26.04, so the role asserts the overlay file and `modinfo` instead
of installing anything. The board has an ID EEPROM, and the firmware's HAT
table already maps it to `hifiberry-dacplus-std` (`Mapped HAT to overlay
'hifiberry-dacplus-std'` in `vclog --msg`): the card works before any
change, next to the on-board and HDMI cards.

`config.txt`: `dtparam=audio=on` becomes `dtparam=audio=off` and
`dtoverlay=vc4-kms-v3d` becomes `dtoverlay=vc4-kms-v3d,noaudio`, both in
place: a base `dtparam=` must come before the first `dtoverlay=`, and the
KMS overlay must not be loaded twice; the role asserts that the image has
exactly one of each. A marked block at the end, in `[all]`, holds
`force_eeprom_read=0` and `dtoverlay={{ audio_output_hifiberry_overlay }}`:
with the EEPROM lookup on, the firmware would load the EEPROM's overlay as
well, and the variable would not decide alone (`""` drops the block and
leaves the choice to the EEPROM). A change notifies a reboot handler that
waits for the host to return. Every run re-checks the three, so a package
update that rewrites `config.txt` is repaired by the next run.

### Dedicated user `player`

A system user `player` (not `audio`, which is an existing group) with
groups `audio`, `bluetooth` (BlueZ's D-Bus policy in Ubuntu lets it talk
to BlueZ)
and `systemd-journal` (for the agent's error reading), and `pipewire` (the
real-time limits PipeWire ships in `/etc/security/limits.d/`, instead of
rtkit). `loginctl enable-linger player` starts its `systemd --user` at
boot. User units are managed with `ansible.builtin.systemd_service`
(`scope: user`) via `become_user: player` and
`XDG_RUNTIME_DIR=/run/user/<uid>`; `systemctl --user -M player@` would
work from root too, but the module has no option for it. Configuration in
the player's home is written as root with `owner: player`, so nothing is
copied as the unprivileged user.

Alternative considered: system-wide PipeWire. Rejected: unsupported upstream
and fights WirePlumber's per-user design.

### PipeWire + WirePlumber, headless

Packages: `pipewire`, `wireplumber`, `libspa-0.2-bluetooth`, plus
`pipewire-alsa` (plain ALSA programs such as `speaker-test` go through
PipeWire instead of failing on the busy card) and `alsa-utils` (`amixer`,
`alsactl`, the mixer restore at boot); no Recommends (`pipewire-pulse`,
`rtkit`). The packages enable PipeWire's user units for every user; the
role disables that globally and enables them for `player` only, so an SSH
login does not start a second sound server that competes for the card.
Two WirePlumber drop-ins in `~player/.config/wireplumber/wireplumber.conf.d/`:

- `monitor.bluez.seat-monitoring = disabled`: WirePlumber otherwise
  enables Bluetooth only while the user owns an active login seat, which a
  lingering headless user never does. This is the usual cause of "BT audio
  works only while someone is logged in".
- `bluez5.roles = [ a2dp_sink ]`: the Pi acts only as an A2DP sink; no
  HSP/HFP, so phones never route calls to it.

Volume: the ALSA card's `Digital` control is set to
`audio_output_alsa_digital_volume` (default `0dB`; PipeWire's ALSA profiles
do not drive this element, so it stays where it is set) with `amixer`, read first so a re-run changes nothing, and
stored with `alsactl store`. The PipeWire sink volume is set to 100% once
with `wpctl` (WirePlumber remembers it). Phones' absolute volume (AVRCP)
then changes only their own stream node.

Alternative considered: bluez-alsa with ALSA `dmix`. Rejected in
exploration: manual codec and volume wiring, fixed-rate resampling.

### Bluetooth: BlueZ configured hidden; the agent is the pairing gate

`/etc/bluetooth/main.conf` (the whole file; the package's copy is comments
only): `Name = {{ bluetooth_sink_name }}`, `Class = 0x240414`
(audio/video, loudspeaker, audio service), `DiscoverableTimeout =
{{ bluetooth_sink_pairing_window }}`, `PairableTimeout =
{{ bluetooth_sink_pairing_window }}`,
`AlwaysPairable = false`; `[Policy] AutoEnable = true`. Discoverable is off
after every bluetoothd start.

Pairing is gated in two places so neither alone must be perfect:

1. Adapter properties: the agent sets `Pairable = false` and
   `Discoverable = false` on start and whenever the adapter (re)appears,
   and sets both true only while the window is open. BlueZ's own timeouts
   close them even if the agent dies mid-window. Found on the Pi (BlueZ
   5.85): registering an agent switches the adapter to bondable, i.e.
   `Pairable = true`, so the agent hides the adapter again after
   registering; and right after bluetoothd starts the adapter is missing
   or unpowered, so the agent registers anyway and hides it once the
   adapter reports `Powered = true`.
2. The agent registers itself as BlueZ's default pairing agent
   (`NoInputNoOutput`), accepts requests only while the window is open,
   rejects them otherwise, and marks a newly paired device `Trusted`.

`bluez` is ensured installed and the `bluetooth` service enabled.
`pi-bluetooth` is not: on 26.04 it is an empty transitional package (the
kernel attaches the Pi's UART-connected chip itself; the first Pi shows
`hci0` with `hci_uart` and `btbcm` loaded). The first Bluetooth task confirms `bluetoothctl list`
shows the adapter before anything else is built on it.

### Renderer: upmpdcli + mpd in the user session

mpd from the Ubuntu archive; the system `mpd.service` and `mpd.socket` are
masked (before the package is installed, so they never start). The
package's user unit `mpd.service` reads `~player/.config/mpd/mpd.conf`:
`bind_to_address "127.0.0.1"`, `port "6600"`, one `audio_output` of type
`pipewire`, no `music_directory` (streams only), `state_file` for restarts
with `restore_paused` (a reboot does not start music), no zeroconf. The
package's user `mpd.socket` listens on port 6600 on every address and is
masked for `player`.

upmpdcli from the author's Launchpad PPA (`jean-francois-dockes/upnpp1`):
checked on 2026-12-22, it publishes `upmpdcli 1.10.2-1~ppa1~resolute1` for
arm64, and the Ubuntu archive has no `upmpdcli` for 26.04. The PPA's
signing key (fingerprint `BD1EC68CAB92BBD56698F1C507971A38C8A2CA38`, which
verifies the PPA's resolute `InRelease`) is stored in the role (`files/`),
as `ansible-workstation`'s editor role does for its PPA, and the role
asserts the deployed key's fingerprint; the source is a deb822 file with
`Signed-By`, and an APT pin at priority 100 keeps the PPA from replacing
any package the archive has. The system `upmpdcli.service` is masked
before the package is installed (its postinst would start it); a user unit
in `~player/.config/systemd/user/` runs it with a templated
`upmpdcli.conf`: `friendlyname = {{ upnp_renderer_name }}`, `mpdhost = 127.0.0.1`,
`openhome = 1`, `upnpav = 1`, `upnpiface = wlan0` (never announce on the
rescue port), `cachedir` in the player's home (stable renderer UUID). It
restarts every 10 s until Wi-Fi has an address: a user unit cannot order
itself after the system's `network-online.target`. No media-server or streaming plugin packages are installed.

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
get_throttled` (`raspi-utils-core` on 26.04); streams from `pw-dump` (JSON)
and mpd status. `vcgencmd` opens `/dev/vcio`, which Ubuntu leaves
root-only (no udev rule, and no sysfs `get_throttled` on its kernel); the
`host_agent` role adds a udev rule giving it to the `video` group, which
the audio user joins.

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
  back to `hifiberry-dacplus` via `audio_output_hifiberry_overlay`.
- [Raspberry Pi specifics on Ubuntu (overlay, codec module, Bluetooth
  helper) differ from Raspberry Pi OS guides] → Each is checked on the Pi
  as the first task of its group. Found on 26.04: overlays under
  `current/`, the codec in the base modules package, `pi-bluetooth` empty
  (see the decisions above).
- [The PPA has no arm64 build for 26.04] → First upmpdcli task checks the
  PPA; fallback is the Ubuntu archive's `upmpdcli` if it carries one,
  otherwise stop and revisit (not a silent source switch). Checked: the
  PPA has a resolute arm64 build; the archive has none.
- [A third-party PPA replaces archive packages] → Pinned at priority 100:
  it supplies only what the archive lacks.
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
