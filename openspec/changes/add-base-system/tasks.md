# Tasks

## 1. Toolchain and repository skeleton

- [x] 1.1 Add `pyproject.toml` (ansible-core 2.22, ansible-lint, yamllint, invoke, prek), `.python-version` and `uv.lock`; verify `uv sync --frozen` installs them and `ansible --version` reports 2.22
- [x] 1.2 Add `ansible-workstation` as a submodule at `vendor/ansible-workstation`, pinned to its current `main` commit; verify `git clone --recurse-submodules` of the branch contains `vendor/ansible-workstation/roles/{base,shell,chezmoi,docker}`
- [x] 1.3 Add `ansible.cfg` (inventory, `roles_path = roles`, `become`, `interpreter_python`, `inject_facts_as_vars = false`), `inventory.yml` with the host as `<hostname>.local`, and `host_vars/<hostname>.yml`; verify `ansible-inventory --list` shows the host
- [x] 1.4 Add `tasks.py` with `ping`, `run-playbook` (with `--check` adding `--diff`) and `lint`; verify `invoke --list` shows all three
- [x] 1.5 Add `.yamllint`, `.ansible-lint` (both excluding `vendor/`) and `.pre-commit-config.yaml` (prek hooks for yamllint and ansible-lint); verify `invoke lint` passes and reports nothing from `vendor/`
- [x] 1.6 Add `.github/renovate.json5` (the owner's usual location) with the `git-submodules` manager enabled; verify with `renovate-config-validator`
- [x] 1.7 Add `.github/workflows/lint.yml` (checkout with submodules, `uv sync --frozen`, `invoke lint`) without editing the managed workflows; verify it passes on the branch's pull request
- [x] 1.8 Write the toolchain and usage section of `README.adoc` (clone with submodules, `uv sync`, invoke tasks, moving the submodule); verify `asciidoctor --failure-level WARN` renders it without warnings

## 2. Provisioning guards and first boot

- [x] 2.1 Write the first-boot section of `README.adoc`: bootloader "USB Boot" utility image, Imager settings (Ubuntu Server 26.04 LTS 64-bit onto the USB3 disk, hostname, user, password, SSH key, Wi-Fi with country, time zone), checking `sudo -n true`, and the `system_usb_storage_quirks` fallback; verify it renders without warnings
- [x] 2.2 Implement the `provisioning` role asserting Raspberry Pi 4, Ubuntu 26.04 aarch64, a root file system not on `mmcblk`, and passwordless sudo, plus `playbooks/provisioning.yml`; verify `invoke run-playbook --playbook=playbooks/provisioning.yml` passes on the Pi
- [x] 2.3 Add `system_usb_storage_quirks` handling to `/boot/firmware/current/cmdline.txt` and, while it exists, `new/cmdline.txt` (no entry when the list is empty); verify `--check` reports no change with the default empty list
- [ ] 2.4 Verify `invoke ping` reaches the freshly imaged Pi by `<hostname>.local` (if the image does not announce itself over mDNS yet, use its IP once and note it in the first-boot section until the network playbook has run)

## 3. System

- [x] 3.1 Add `playbooks/system.yml`: provisioning, then the shared `base`, `shell` and `chezmoi` roles by path, then the `system` role; verify `chezmoi --version` and `tmux -V` work on the Pi after a run
- [x] 3.2 Implement the `system` role's reboot when `/var/run/reboot-required` exists, waiting for SSH; verify a second run of `system.yml` reports `changed=0`
- [x] 3.3 Purge snapd and pin it to priority -1; verify `apt-cache policy snapd` shows the pin and `systemctl list-units 'snap*'` is empty after a reboot
- [x] 3.4 Disable cloud-init once `cloud-init status` reports it finished (`done`, or `error` after a failed module); verify after a reboot that `systemctl status cloud-init` shows it did not run and `/etc/netplan/50-cloud-init.yaml` is unchanged
- [x] 3.5 Add the persistent journal drop-in with `system_journal_max_use` (default `500M`) and restart journald on change; verify `journalctl --boot=-1` shows the previous boot after a reboot
- [x] 3.6 Document the system playbook, its variables and the chezmoi step (the chezmoi repository's `install.sh` as the login user) in `README.adoc`; verify `invoke lint` passes and the document renders without warnings

## 4. Network

- [ ] 4.1 Install and enable `avahi-daemon`; verify `<hostname>.local` resolves from a LAN device
- [ ] 4.2 Write `/etc/netplan/60-rescue.yaml` (eth0 link-local IPv4/IPv6 only, no DHCP, optional), validate with `netplan generate`, apply; verify `netplan get network.ethernets.eth0` shows DHCP off and a laptop on a direct cable reaches `ssh <user>@<hostname>.local`
- [x] 4.3 Assert IPv4 and IPv6 forwarding are disabled; verify the assertion fails when `net.ipv4.ip_forward` is 1 and passes otherwise
- [x] 4.4 Read the access points from `/etc/netplan/50-cloud-init.yaml` under `no_log`, write them complete to `/etc/netplan/61-wifi-band.yaml` with `band: 5GHz` added (`network_wifi_band`; netplan replaces, not merges, an access point defined twice), validate and apply after the rescue port tasks; verify a `-v` run shows no passphrase and `iw dev wlan0 link` reports a 5 GHz frequency
- [x] 4.5 Add `iw` and the `wifi-powersave-off.service` oneshot unit; verify `iw dev wlan0 get power_save` is `off` after a reboot
- [x] 4.6 Add `playbooks/network.yml` and document the rescue-port procedure (cable, wait for a link-local address, `ssh <user>@<hostname>.local`, IPv6 fallback) and `network_wifi_band` in `README.adoc`; verify `invoke lint` passes and the document renders without warnings
- [x] 4.7 Add `avahi-name-check.timer`, which restarts avahi when it announces another name than the host's; verify that after `busctl call org.freedesktop.Avahi / org.freedesktop.Avahi.Server SetHostName s <hostname>-2` the timer restores `<hostname>.local`, and a second run reports `changed=0`

## 5. Docker

- [x] 5.1 Add `playbooks/docker.yml`: provisioning, the shared `docker` role with `docker_manage_group: false`, then this repository's `docker` role; verify `docker compose version` on the Pi and that `id <user>` does not list `docker`
- [x] 5.2 Implement the `docker` role: merge json-file log rotation (`docker_log_max_size` 10m, `docker_log_max_file` 3) into `/etc/docker/daemon.json`, keep the service started, restart on change; verify `docker info` shows the log options and a second run reports `changed=0`
- [x] 5.3 Add `playbooks/site.yml` importing provisioning, system, network and docker in order; verify `invoke lint` passes

## 6. Integration on the Pi

- [x] 6.1 Run `invoke run-playbook --playbook=playbooks/site.yml` on the freshly imaged Pi, then run it again; verify the second run reports `changed=0`
- [ ] 6.2 Reboot the Pi and verify it comes back on 5 GHz Wi-Fi, answers on the rescue port, Docker is running, and `free -m` shows no snapd or cloud-init processes

## Workflow follow-up

- Archive the change after the pull request is merged and the Pi has passed group 6.
