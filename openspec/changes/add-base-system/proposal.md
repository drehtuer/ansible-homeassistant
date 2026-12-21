# Proposal

## Why

A Raspberry Pi 4 (2 GB) will run Home Assistant and act as an audio player
(the `add-home-assistant` and `add-audio-player` changes). It must be
possible to rebuild it from scratch after a disk failure, or to move it to
another Pi 4, without redoing anything by hand beyond the first boot. This
change lays the foundation both later changes build on: the repository's
Ansible toolchain, a host that boots from USB, a network link that cannot
lock the operator out, and Docker.

The host runs Ubuntu Server 26.04 LTS, the same OS as the owner's other
Ansible-managed machines, so the general-purpose roles of
`ansible-workstation` (base packages, shell tools, chezmoi, Docker) are
reused instead of duplicated. User settings (dotfiles, SSH config) come
from the separate chezmoi repository. This repository covers only what is
specific to the Raspberry Pi, Home Assistant and audio.

## What Changes

- Ansible project skeleton matching the owner's other Ansible repositories:
  `pyproject.toml` + `uv.lock` (ansible-core 2.22), `ansible.cfg`, an
  inventory with the one Pi, one playbook per concern, `invoke` tasks, and
  ansible-lint / yamllint in prek and CI.
- `ansible-workstation` included as a git submodule pinned to a commit; its
  `base`, `shell`, `chezmoi` and `docker` roles are used unchanged.
- A documented first boot: the Pi's bootloader is set to boot from USB,
  then Raspberry Pi Imager writes Ubuntu Server 26.04 LTS (64-bit) directly
  to the USB3 disk with hostname, user, password, SSH key and Wi-Fi set in
  its customisation (cloud-init). Ansible takes over over SSH. No secret is
  stored in the repository, encrypted or not.
- chezmoi is installed; applying the dotfiles stays a manual step with the
  chezmoi repository's own installer.
- Playbooks refuse to run unless the host is a Pi 4 on Ubuntu 26.04
  (64-bit) with its root file system on USB, not the SD card.
- Wi-Fi is restricted to the 5 GHz band with power saving off; Bluetooth
  shares the 2.4 GHz radio and USB3 interferes with 2.4 GHz.
- A rescue port: the Ethernet interface gets IPv4 and IPv6 link-local
  addresses only and the host is announced over mDNS, so a laptop connected
  by cable reaches it by `<hostname>.local` with no DHCP server.
- cloud-init is disabled after the first boot, and snapd is removed to
  leave RAM to the services.
- A persistent, size-capped systemd journal so logs survive a reboot.
- Docker from the Ubuntu archive with container log rotation.

## Capabilities

### New Capabilities

- `tooling-and-ci`: the repository's toolchain, the shared roles it pulls
  in, entry points (`invoke`), linting and CI checks.
- `provisioning`: how a Pi becomes a managed host: first boot with Imager,
  inventory, connection and privilege escalation, the no-secrets rule, and
  the platform and USB-root guards.
- `network`: the 5 GHz Wi-Fi link, the Ethernet rescue port with link-local
  addressing and mDNS, and SSH reachability on both.
- `system`: host-wide settings: base packages and chezmoi, package
  upgrades and reboots, the persistent journal, and what is removed or
  disabled from the stock image.
- `docker`: the container engine and Compose the later services run on.

### Modified Capabilities

None; this is the first change in the repository.

## Impact

- New files: `pyproject.toml`, `uv.lock`, `.python-version`, `ansible.cfg`,
  `inventory.yml`, `host_vars/`, `playbooks/`, `roles/{provisioning,network,
  system,docker}`, `.gitmodules` + `vendor/ansible-workstation`,
  `tasks.py`, lint configs, `.pre-commit-config.yaml`, `.github/renovate.json5`
  (submodule updates), a lint workflow under `.github/workflows/`, and
  `README.adoc` content.
- `.github/workflows/` files other than the new lint workflow are managed
  by ansible-github and are not edited here.
- A change in `ansible-workstation` reaches the Pi only when the submodule
  commit is moved in this repository.
- Verified on the Pi itself; there is no lab host. Network changes are
  applied over Wi-Fi with the rescue port as the fallback, so the rescue
  port is configured and tested before the Wi-Fi configuration is touched.
- No maintenance window needed: the host serves nothing yet.
