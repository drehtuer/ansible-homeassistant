# Tasks

## 1. Dependencies

- [x] 1.1 Add `requirements.yml` pinning `community.docker` and an `invoke` step (or `uv`-installed hook) that installs it; verify `ansible-doc community.docker.docker_compose_v2` works after a fresh install
- [x] 1.2 Extend `.github/renovate.json5` with a custom regex manager for `# renovate: datasource=docker` comments in role defaults; verify with `npx renovate-config-validator` (or `renovate-config-validator` in the build container)

## 2. MQTT broker

- [ ] 2.1 Implement the `mqtt_broker` role: `/srv/mosquitto/{config,data}` (data owned by 1883), `mosquitto.conf` (loopback listener, anonymous, persistence), templated `compose.yaml` with the pinned image and host networking, deployed with `docker_compose_v2`; verify `docker exec mosquitto mosquitto_pub -h 127.0.0.1 -t test -m hi -r` and `docker exec mosquitto mosquitto_sub -h 127.0.0.1 -t test -C 1` on the Pi (the image ships the clients; the host gets none)
- [ ] 2.2 Verify from another LAN device that port 1883 on the Pi refuses connections
- [ ] 2.3 Restart the broker container and verify the retained `test` message is still delivered; then clear it
- [x] 2.4 Add `playbooks/mqtt_broker.yml` and a `README.adoc` section on the broker (address, no credentials, loopback only); verify `invoke lint` passes and the document renders without warnings

## 3. Home Assistant

- [ ] 3.1 Implement the `home_assistant` role: `/srv/homeassistant/config` directory only, templated `compose.yaml` (pinned image, host network, not privileged, no devices, no D-Bus, `/etc/localtime` and `TZ`, `restart: unless-stopped`), deployed with `docker_compose_v2`; verify the container is running and `docker inspect` shows `Privileged=false` and no devices
- [ ] 3.2 Verify the onboarding page loads from a phone on the home Wi-Fi at `http://<hostname>.local:8123`
- [ ] 3.3 Complete onboarding, then re-run the playbook; verify it reports `changed=0` and the Home Assistant user still exists
- [x] 3.4 Add `playbooks/home_assistant.yml`, add both playbooks to `playbooks/site.yml` after `docker`, and write the "Home Assistant first start" section of `README.adoc` (onboarding, FRITZ!SmartHome, Philips Hue, MQTT integration settings, the expected Bluetooth log message, enabling Renovate); verify `invoke lint` passes and the document renders without warnings

## 4. Integration on the Pi

- [ ] 4.1 Verify the FRITZ!Box and the Hue bridge appear as discovered integrations, add both, and switch one FRITZ! socket and one Hue light from the UI
- [ ] 4.2 Add the MQTT integration with broker `127.0.0.1`; verify with "Listen to a topic" in the MQTT integration that a message published with `docker exec mosquitto mosquitto_pub` arrives
- [ ] 4.3 Reboot the Pi; verify both containers come back, the integrations still work and `free -m` shows memory to spare for the audio stack

## Workflow follow-up

- Archive the change after the pull request is merged and the Pi has passed group 4.
