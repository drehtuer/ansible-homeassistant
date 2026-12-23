# Tasks

## 1. Audio output

- [x] 1.1 Check on the Pi that `/boot/firmware/overlays/hifiberry-dacplus-std.dtbo` exists and whether `modinfo snd_soc_pcm512x_i2c` needs `linux-modules-extra-raspi`; record the result in the role defaults
  - Result (kernel `7.0.0-1017-raspi`): the overlay is `/boot/firmware/current/overlays/hifiberry-dacplus-std.dtbo` (piboot-try, `os_prefix=current/`); the codec module is in `linux-modules-7.0.0-1017-raspi`, and `linux-modules-extra-raspi` does not exist on 26.04. The board's ID EEPROM is already mapped by the firmware to `hifiberry-dacplus-std` (`vclog --msg`), so `config.txt` gets `force_eeprom_read=0` next to the explicit overlay. Recorded in `roles/audio_output/defaults/main.yml` and `design.md`.
- [x] 1.2 Implement the `audio_output` role's `config.txt` block (`dtparam=audio=off`, `vc4-kms-v3d,noaudio`, `dtoverlay={{ hifiberry_overlay }}` defaulting to `hifiberry-dacplus-std`) with a reboot handler; verify after the reboot that `aplay -l` lists only the HiFiBerry card (fall back to `hifiberry-dacplus` and re-verify if it does not appear)
- [x] 1.3 Create user `player` (groups `audio`, `bluetooth`, `systemd-journal`) with linger enabled; verify `loginctl show-user player -p Linger` is `yes` and `systemctl --user -M player@ status` works after a reboot without login
- [x] 1.4 Install `pipewire`, `wireplumber`, `libspa-0.2-bluetooth` and enable them in `player`'s session; verify `wpctl status` (as `player`) shows the HiFiBerry sink as default
- [x] 1.5 Set the ALSA `Digital` control to `alsa_digital_volume` (read-before-write, `alsactl store`) and the PipeWire sink to 100%; verify a second run reports `changed=0` and `speaker-test -c2 -twav` (as `player`) is heard on the stereo
- [x] 1.6 Add `playbooks/audio_output.yml` and a `README.adoc` section (overlay variable, the three `config.txt` lines for manual rollback, volume model); verify `invoke lint` passes and the document renders without warnings

## 2. Bluetooth sink

- [x] 2.1 Write `/etc/bluetooth/main.conf` settings (name, class, discoverable/pairable timeouts, `AlwaysPairable = false`, `AutoEnable`) and ensure `bluez` is installed and `bluetooth` is enabled (`pi-bluetooth` is an empty transitional package on 26.04 and is not installed; the kernel attaches the chip, `hci0` exists); verify `bluetoothctl list` shows the adapter and `bluetoothctl show` reports the name, `Discoverable: no` after a restart of `bluetooth`
- [x] 2.2 Add the WirePlumber drop-ins (`monitor.bluez.seat-monitoring = disabled`, `bluez5.roles = [ a2dp_sink ]`); verify after a reboot without login that `wpctl status` lists the Bluetooth monitor
- [x] 2.3 Pair a phone and verify music plays on the stereo, also after a Pi reboot, and that `bluetoothctl show` lists the audio sink and no headset or hands-free profile
- [x] 2.4 Add `playbooks/bluetooth_sink.yml` and a `README.adoc` section (pairing via Home Assistant, removing a device with `bluetoothctl remove`); verify `invoke lint` passes and the document renders without warnings

## 3. UPnP renderer

- [x] 3.1 Check the PPA `jean-francois-dockes/upnpp1` for an arm64 build for 26.04; store its signing key in the role and record the fingerprint (if none exists, check `apt-cache policy upmpdcli` in the Ubuntu archive and stop for a decision)
  - Result (2026-12-22): the PPA publishes `upmpdcli 1.10.2-1~ppa1~resolute1` for arm64 (Launchpad API, `Packages` of `dists/resolute/main/binary-arm64`); the archive has no `upmpdcli` for resolute. Key `roles/upnp_renderer/files/upnpp1-ppa.asc`, fingerprint `BD1EC68CAB92BBD56698F1C507971A38C8A2CA38` (matches Launchpad's `signing_key_fingerprint`; verifies the resolute `InRelease`), recorded in the role defaults.
- [x] 3.2 Configure mpd as a `player` user unit (system units disabled and masked; loopback, port 6600, pipewire output, no music directory, state file); verify `echo status | nc 127.0.0.1 6600` answers and port 6600 is refused from another LAN device
- [x] 3.3 Add the PPA as a deb822 source with the pinned key, install it without plugin packages, run it as a `player` user unit with the templated `upmpdcli.conf` (`upnpiface = wlan0`, OpenHome on); verify a UPnP control app on the phone lists the renderer and plays a track on the stereo
- [x] 3.4 Verify with an SSDP search that the Pi offers the renderer and the OpenHome playlist service, and no media server
- [x] 3.5 Add `playbooks/upnp_renderer.yml` and a `README.adoc` section (renderer name, Home Assistant MPD integration at `127.0.0.1:6600`, DLNA DMR integration, interruption behaviour); verify `invoke lint` passes and the document renders without warnings

## 4. Host agent

- [x] 4.1 Check `apt-cache policy` on the Pi for `python3-paho-mqtt`, `python3-dbus-next`, `python3-mpd`, `python3-systemd` and the package providing `vcgencmd`; record the result and settle any missing package before writing code
- [x] 4.2 Add `pytest` to the dev dependencies and an `invoke test` task, and run it in the lint workflow; verify `invoke test` runs (no tests yet) locally and in CI
- [x] 4.3 Implement the agent skeleton: config loading, MQTT connection with LWT availability, reconnect, discovery publishing and republish on `homeassistant/status` = `online`; verify with unit tests for the discovery payloads
- [ ] 4.4 Implement the pairing window: BlueZ default agent (`NoInputNoOutput`), adapter kept non-pairable and hidden outside the window, window open/extend/close timer, new devices trusted, button and binary sensor; verify with unit tests for the gate and timer, then on the Pi: an unpaired phone cannot see or pair outside the window and pairs within it
- [x] 4.5 Implement Bluetooth device and active-stream status (BlueZ, `pw-dump`, mpd); verify with unit tests on recorded `pw-dump` output and on the Pi by connecting a phone and starting UPnP playback
- [x] 4.6 Implement health (temperature, `vcgencmd get_throttled` decoded, memory, disk, Wi-Fi signal, uptime) and journal errors; verify with unit tests for the throttling bit decoding and on the Pi that `logger -p err test` raises the error count
- [ ] 4.7 Implement the `host_agent` role: deploy to `/opt/pi-agent`, templated config, `pi-agent.service` user unit; verify the device and its entities appear in Home Assistant, and stopping the service makes them unavailable
- [x] 4.8 Add `playbooks/host_agent.yml`, add all four audio playbooks to `playbooks/site.yml` after `home_assistant`, and write the agent's `README.adoc` section (entities, topics, configuration); verify `invoke lint` and `invoke test` pass and the document renders without warnings

## 5. Integration on the Pi

- [ ] 5.1 Play music from a phone over Bluetooth and trigger a Home Assistant TTS message on the MPD player; verify both are heard together and the Bluetooth stream continues
- [ ] 5.2 Play music over UPnP and trigger a Home Assistant TTS message; verify the announcement plays and the music stays stopped
- [ ] 5.3 Open the pairing window from Home Assistant, reboot during the window, and verify the Pi is hidden and not pairable after the reboot
- [x] 5.4 Run `playbooks/site.yml` twice and reboot; verify the second run reports `changed=0`, all audio services and the agent come back without login, and `free -m` shows memory to spare

Text-to-speech is off for now (2026-12-23), so 5.1 and 5.2 wait until it is wanted.

## Workflow follow-up

- Archive the change after the pull request is merged and the Pi has passed group 5.
