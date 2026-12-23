# Design

## Context

The repository holds only the files ansible-github rolls out (license,
security policy, four managed workflows, the `docs-check` workflow that runs
`openspec validate --all --strict` and renders `*.adoc`). The target is one
Raspberry Pi 4 Model B with 2 GB RAM, booting Ubuntu Server 26.04 LTS
(arm64, Canonical's certified Pi image) from a USB3 disk. On that image
cloud-init applies Imager's customisation at first boot and writes the
network configuration as netplan (renderer systemd-networkd, Wi-Fi through
wpa_supplicant); snapd is preinstalled.

The owner's `ansible-workstation` repository (public, Ubuntu 26.04) has
general-purpose roles with no dependencies and per-task `become`: `base`
(apt cache, `safe` upgrade, base packages), `shell` (tmux, fzf, ripgrep, ...),
`chezmoi` (pinned .deb with SHA-256, arm64 included; installs, never
applies) and `docker` (Ubuntu's `docker.io`, `docker-buildx`,
`docker-compose-v2`, merges `daemon.json`, optional docker group). The
conventions of the owner's other Ansible repositories apply: uv-locked
ansible-core 2.22, `invoke`, prek, AsciiDoc documentation.

## Goals / Non-Goals

**Goals:**
- One source of truth for general-purpose packages across machines.
- A rebuild is: bootloader once → Imager → `invoke run-playbook` for
  `site.yml` → chezmoi installer.
- No way for a network change to make the host unreachable.

**Non-Goals:**
- Writing the OS image or updating the bootloader EEPROM from Ansible.
- Changing `ansible-workstation`'s roles for the Pi; anything that does not
  fit is solved here with variables or left as is.
- A firewall: the host is only on the home LAN; revisit if a service ever
  listens beyond it.
- Molecule tests: the roles are tied to Pi hardware (Wi-Fi chip, device
  tree, USB boot) that a container cannot emulate. Verification is
  `--check` plus a real run on the Pi.
- Replacing Ubuntu's default unattended-upgrades (security updates, no
  automatic reboot); it stays as shipped.
- Backups: a later change, once Home Assistant and audio work.

## Decisions

### ansible-workstation as a git submodule, roles referenced by path

```
vendor/ansible-workstation/      git submodule, pinned commit
roles/                           this repository's roles (roles_path)
playbooks/system.yml:
  roles:
    - provisioning
    - role: ../vendor/ansible-workstation/roles/base
    - role: ../vendor/ansible-workstation/roles/shell
    - role: ../vendor/ansible-workstation/roles/chezmoi
    - system
```

The workstation roles are referenced by relative path, not added to
`roles_path`: `ansible-workstation` also has `network` and `docker` roles,
and a shared search path would let one name silently shadow the other.
Renovate's `git-submodules` manager proposes submodule moves as pull
requests. `.ansible-lint` and `.yamllint` exclude `vendor/`.

Alternatives considered: `requirements.yml` with a git source (rejected:
`ansible-galaxy` installs one role per repository, or a collection, and
`ansible-workstation` is neither); turning the shared roles into a
collection (rejected for now: worth it only once a third repository needs
them); copying the package lists (rejected: two lists drift).

Variables set here for the shared roles: `docker_manage_group: false`
(no root-equivalent group for the login user). `shell` brings
`wl-clipboard`, useless on a headless host but harmless; accepted rather
than overriding the shared list. `base` brings `build-essential` and
manual pages; accepted for the same reason (the USB disk has room).

### Guards read facts, not files

- Board: `/proc/device-tree/model` starts with `Raspberry Pi 4`.
- OS: `ansible_facts.distribution == "Ubuntu"`, `distribution_version ==
  "26.04"`, architecture `aarch64`.
- Root: the device backing `/` (from `ansible_facts.mounts`) is not an
  `mmcblk*` device.

### First boot: bootloader, then Imager

The Pi 4 boots from USB once its EEPROM's boot order includes USB and the
EEPROM is recent enough for the Ubuntu release. `README.adoc` documents
writing Imager's "Misc utility images → Bootloader → USB Boot" to an SD
card, booting it once, then removing the SD card; then Imager writes Ubuntu
Server 26.04 LTS to the USB disk with the customisation (hostname, user,
password, SSH key, Wi-Fi with country, time zone). The Ubuntu image's first
user gets sudo; `become` relies on passwordless sudo, so the first-boot
section has the operator confirm `sudo -n true` works, and the
provisioning role asserts it.

### Secrets stay with Imager

Imager writes the user, password, SSH key and Wi-Fi passphrase at first
boot. Nothing in the repository needs `ansible-vault`, so there is no
`vault_password_file`. Alternative considered: Wi-Fi passphrase in Vault so
Ansible owns the whole Wi-Fi definition. Rejected by the owner: no secrets
in the repository, encrypted or not.

### Network: netplan drop-ins; cloud-init's file is never edited

cloud-init writes `/etc/netplan/50-cloud-init.yaml` with the Wi-Fi access
point and its passphrase, and usually `eth0` with DHCP. Netplan merges all
files in `/etc/netplan/` in lexical order, mappings merged, later scalars
winning -- except Wi-Fi access points: an access point defined again in a
later file replaces the earlier definition whole (found on the Pi with
netplan 1.2: a drop-in with only `band` dropped the passphrase and took the
Pi off Wi-Fi; `netplan set` behaves the same). The `network` role adds its
own files and never edits cloud-init's:

- `60-rescue.yaml`: `ethernets: eth0: { dhcp4: false, dhcp6: false,
  link-local: [ ipv4, ipv6 ], optional: true }`. `optional` keeps boot from
  waiting for a cable. No addresses, no routes, no nameservers.
- `61-wifi-band.yaml`: each access point of `50-cloud-init.yaml` for
  `wlan0`, complete, with `band: 5GHz` added (host variable
  `network_wifi_band`, default `5GHz`; empty removes the file). Because of
  the replacement rule above it must carry the passphrase: it is read from
  `50-cloud-init.yaml` (not from netplan's merged view, so a broken drop-in
  is repaired rather than copied) and written under `no_log: true` and
  `diff: false`, mode 0600 root, like its source. The passphrase still
  never enters the repository or the output; it now exists in two
  root-only files on the host. Alternative considered: rewriting
  `50-cloud-init.yaml` with the band added -- one copy, but undoing the
  restriction would mean editing cloud-init's file again.
- Wi-Fi power saving: netplan has no key for it, so a oneshot unit
  `wifi-powersave-off.service` (after `sys-subsystem-net-devices-wlan0.device`)
  runs `iw dev wlan0 set power_save off` on every boot; `iw` is installed.

Order: the rescue file is written and applied first; the Wi-Fi file last.
Each change is checked with `netplan generate` before `netplan apply`. If
the Wi-Fi apply leaves the host unreachable, the run fails and the operator
fixes it over the rescue port.

cloud-init is disabled after the first boot (`/etc/cloud/cloud-init.disabled`,
see the system role) so it never re-renders `50-cloud-init.yaml`.

`avahi-daemon` (not in the server image) is installed and enabled without
`allow-interfaces`, so `<hostname>.local` resolves on Wi-Fi and on the
rescue port. IPv4 and IPv6 forwarding stay 0 (Ubuntu default; asserted).

After a Wi-Fi drop avahi 0.8 sometimes reports a conflict on its own name
and stays `<hostname>-2.local` until restarted (seen on the Pi; the trigger
is unproven, and two forced 15 s drops did not reproduce it). A timer
compares avahi's name with the host's every two minutes and restarts avahi
when they differ. If another device really holds the name, avahi gives way
again after each restart. Alternative considered: `use-ipv6=no`, to avoid
announcing over two protocols. Rejected: a guess at the cause, and it would
take the name away from the rescue port's IPv6 fallback.

Alternative considered: switching the host to NetworkManager. Rejected:
netplan with systemd-networkd is the image's default and enough for one
Wi-Fi link and one link-local port. Alternative considered: dnsmasq DHCP on
`eth0`. Rejected: a cable into the home switch would put a rogue DHCP server
on the LAN.

### System role

Runs after the shared `base`, `shell` and `chezmoi` roles:

- Reboot when `/var/run/reboot-required` exists, then wait for SSH.
- `snapd` purged and pinned with an APT preference (`Pin-Priority: -1`) so
  no package pulls it back.
- `/etc/cloud/cloud-init.disabled` created once `cloud-init status` reports
  that the first boot finished: `done`, or `error` when it ran to the end
  but a module failed (on the first Pi, Imager's request to install
  `avahi-daemon` failed; the network role installs it anyway).
- Persistent journal: `/etc/systemd/journald.conf.d/50-persistent.conf`
  with `Storage=persistent` and `SystemMaxUse={{ system_journal_max_use }}`
  (default `500M`); journald restarted on change.

### Docker: shared role plus log rotation

`playbooks/docker.yml` runs the shared `docker` role
(`docker_manage_group: false`), then this repository's `docker` role, which
merges `log-driver: json-file` and `log-opts` (`docker_log_max_size` 10m,
`docker_log_max_file` 3) into `/etc/docker/daemon.json` the way the shared
role merges its MTU (read, combine, write), ensures the service is started,
and restarts it on change.

The same merge sets `bridge: none` and `ip-forward: false`. Docker
otherwise switches IPv4 forwarding on, which would break the `network`
requirement that the host routes nothing between its interfaces. Every
container on this host uses host networking, so no bridge is needed. The
package's first start, before the file is written, has already switched
forwarding on at runtime; the role switches it off again with `sysctl -w`
when it finds it on. Containers set `restart: unless-stopped` in their
Compose files (later changes).

### invoke tasks and CI

`ping`, `run-playbook --playbook=... [--check]` (adds `--diff` with
`--check`), `lint`. `ansible.cfg` sets the inventory, `become`,
`interpreter_python = /usr/bin/python3`, `inject_facts_as_vars = false`. A
new `lint.yml` workflow checks out with submodules and runs `uv sync
--frozen` and `invoke lint`. The managed workflows are not touched; the
`docs-check` workflow already covers `README.adoc` and `openspec/`.

## Risks / Trade-offs

- [Most Raspberry Pi documentation assumes Raspberry Pi OS] → Pi-specific
  steps (bootloader, overlays, Bluetooth) are verified on the Pi before
  anything is built on them; the tasks say so.
- [The home network has no 5 GHz SSID, or the Pi sits at the edge of
  5 GHz range] → Wi-Fi stays down; the rescue port is the way in, and
  `network_wifi_band: ""` allows both bands.
- [Netplan merge semantics differ from expectation (e.g. `eth0` still gets
  DHCP)] → Verified with `netplan get` and `networkctl status eth0` after
  apply; the tasks say so.
- [A WSL-oriented change in ansible-workstation breaks the Pi] → The
  submodule is pinned; moving it is a reviewed pull request followed by a
  `--check` run.
- [Some USB-SATA adapters fail under the UAS driver on the Pi 4] → A
  host variable `system_usb_storage_quirks` (default empty) is added to
  the kernel command line as `usb-storage.quirks=`; documented in the
  first-boot section with how to find the adapter's ID. Ubuntu 26.04 boots
  through piboot-try (`os_prefix=current/`), so the line is
  `/boot/firmware/current/cmdline.txt`, plus `new/cmdline.txt` while a new
  kernel awaits its trial boot; flash-kernel copies `current/` into `new/`
  on each kernel install. The top-level `cmdline.txt` is not read.
- [A full upgrade on every run changes the system without review] →
  Accepted for a single appliance; the shared role's `safe` upgrade never
  removes packages.

## Migration Plan

Greenfield. Order on the Pi: bootloader → Imager → `invoke ping` →
`system` → `network` (after testing the rescue port with a cable once) →
`docker` → chezmoi installer as the login user.
