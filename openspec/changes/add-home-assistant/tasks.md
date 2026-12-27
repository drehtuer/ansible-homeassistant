# Tasks

## 1. Dependencies

- [x] 1.1 Add `requirements.yml` pinning `community.docker` and an `invoke` step (or `uv`-installed hook) that installs it; verify `ansible-doc community.docker.docker_compose_v2` works after a fresh install
- [x] 1.2 Extend `.github/renovate.json5` with a custom regex manager for `# renovate: datasource=docker` comments in role defaults; verify with `npx renovate-config-validator` (or `renovate-config-validator` in the build container)

## 2. MQTT broker

- [x] 2.1 Implement the `mqtt_broker` role: `/srv/mosquitto/{config,data}` (data owned by 1883), `mosquitto.conf` (loopback listener, anonymous, persistence), templated `compose.yaml` with the pinned image and host networking, deployed with `docker_compose_v2`; verify `docker exec mosquitto mosquitto_pub -h 127.0.0.1 -t test -m hi -r` and `docker exec mosquitto mosquitto_sub -h 127.0.0.1 -t test -C 1` on the Pi (the image ships the clients; the host gets none)
- [x] 2.2 Verify from another LAN device that port 1883 on the Pi refuses connections
- [x] 2.3 Restart the broker container and verify the retained `test` message is still delivered; then clear it
- [x] 2.4 Add `playbooks/mqtt_broker.yml` and a `README.adoc` section on the broker (address, no credentials, loopback only); verify `invoke lint` passes and the document renders without warnings
- [x] 2.5 Add the network listener with logins and topic limits (`mqtt_broker_clients`); verify in a throwaway container of the pinned image that anonymous and wrong logins are refused, foreign topics are rejected, and loopback clients still need no login
- [ ] 2.6 Deploy it to the Pi and verify a PC's HASS.Agent sensors appear in Home Assistant

## 3. Home Assistant

- [x] 3.1 Implement the `home_assistant` role: `/srv/homeassistant/config` directory only, templated `compose.yaml` (pinned image, host network, not privileged, no devices, no D-Bus, `/etc/localtime` and `TZ`, `restart: unless-stopped`), deployed with `docker_compose_v2`; verify the container is running and `docker inspect` shows `Privileged=false` and no devices
- [ ] 3.2 Verify the onboarding page loads from a phone on the home Wi-Fi at `http://<hostname>.local:8123`
- [x] 3.3 Let the playbook do the first-start setup, log in as the owner, then re-run the playbook; verify it reports `changed=0` and the Home Assistant user still exists
- [x] 3.4 Add `playbooks/home_assistant.yml`, add both playbooks to `playbooks/site.yml` after `docker`, and write the "Home Assistant first start" section of `README.adoc` (onboarding, FRITZ!SmartHome, Philips Hue, MQTT integration settings, the expected Bluetooth log message, enabling Renovate); verify `invoke lint` passes and the document renders without warnings
- [x] 3.5 Add `files/setup.py` and the setup tasks; verify on a throwaway container of the pinned image that a first run sets up owner, core settings and MQTT, a second reports `changed=0`, a wrong password fails clearly, and no output holds the password
- [x] 3.6 Add the MCP server integration (`home_assistant_mcp_server`); verify on the Pi that `/api/mcp` lists its tools with an administrator's token and answers 401 without one
- [x] 3.7 Install Marketplace integrations (`home_assistant_marketplace`, `greghesp/ha-bambulab`); verify on the Pi that it is loaded after the restart and that a run after a restart reports `changed=0`
- [x] 3.8 Mount `/srv/homeassistant/media` at `/media`; verify on the Pi that a file written there survives recreating the container
- [ ] 3.9 Create the dashboards in `home_assistant_dashboards`; verify on a throwaway container that each is created once and a second run keeps an edited dashboard, and on the Pi that _Power_ shows its graphs and that a run with the dashboards there reports `changed=0`
- [x] 3.10 Configure the energy dashboard from `home_assistant_electricity`; verify on a throwaway container that the result equals the settings on the Pi and that a second run keeps a changed price
- [ ] 3.11 Turn on automatic backups (`home_assistant_backup_*`); verify on throwaway containers with a Nextcloud that a backup reaches both places, a second run changes nothing and a restore brings back the owner and a dashboard, and on the Pi that the next `celaeno` copy holds a backup

## 4. Integration on the Pi

- [x] 4.1 Verify the FRITZ!Box and the Hue bridge appear as discovered integrations, add both, and switch one FRITZ! socket and one Hue light from the UI
- [ ] 4.2 Verify the MQTT integration the playbook added: with "Listen to a topic" in the MQTT integration, a message published with `docker exec mosquitto mosquitto_pub` arrives
- [x] 4.3 Reboot the Pi; verify both containers come back, the integrations still work and `free -m` shows memory to spare for the audio stack

## Workflow follow-up

- Archive the change after the pull request is merged and the Pi has passed group 4.
