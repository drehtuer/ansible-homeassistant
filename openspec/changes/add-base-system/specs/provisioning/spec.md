# Spec Delta

## Purpose

Defines how a Raspberry Pi 4 becomes the managed host: the manual first boot, how Ansible connects to it, where secrets live, and the guards that stop a run on the wrong kind of host.

## ADDED Requirements

### Requirement: Documented first boot
`README.adoc` SHALL document the manual steps: setting the Pi's bootloader to boot from USB, then writing Ubuntu Server 26.04 LTS (64-bit) with Raspberry Pi Imager directly to the USB3 disk, with hostname, user, password, SSH public key, Wi-Fi network and locale set in Imager's customisation.

#### Scenario: Rebuilding after a disk failure
- **WHEN** the operator follows the first-boot section on a new disk and then runs every playbook
- **THEN** the host ends up in the configured state without further manual steps on the host

### Requirement: No secrets in the repository
The repository SHALL NOT contain passwords, private keys, Wi-Fi passphrases or tokens, encrypted or not. Credentials the host needs SHALL be set at first boot by Imager, and playbooks SHALL modify existing credentials-bearing configuration without reading or rewriting the secret.

#### Scenario: Wi-Fi settings changed by a playbook
- **WHEN** a playbook changes the Wi-Fi band
- **THEN** the passphrase set by Imager stays in place and never appears in the repository, in task output or in the inventory

### Requirement: Connection and privilege escalation
Playbooks SHALL connect over SSH as the user created by Imager, with key authentication, and SHALL escalate with sudo. The host's address SHALL come from the inventory as `<hostname>.local`.

#### Scenario: Ping
- **WHEN** the operator runs `invoke ping` after first boot
- **THEN** the host answers through mDNS name resolution without an IP address in the inventory

### Requirement: Root file system on USB only
Every playbook SHALL fail before making changes if the root file system is on the SD card, because the host is designed to run without one.

#### Scenario: Host booted from SD card
- **GIVEN** the root file system is on an `mmcblk` device
- **WHEN** any playbook runs
- **THEN** it stops with a message pointing to the first-boot section and changes nothing

#### Scenario: Host booted from USB
- **GIVEN** the root file system is on a USB disk
- **WHEN** any playbook runs
- **THEN** the guard passes

### Requirement: Supported hardware and OS
Playbooks SHALL fail before making changes unless the host is a Raspberry Pi 4 running 64-bit Ubuntu 26.04, so that board-specific settings are never applied to other hardware or another OS release.

#### Scenario: Other board
- **WHEN** a playbook runs on a host whose device-tree model is not a Raspberry Pi 4
- **THEN** it stops with a message naming the detected model

#### Scenario: Other OS release
- **WHEN** a playbook runs on a Pi 4 with an Ubuntu release other than 26.04
- **THEN** it stops with a message naming the detected release

### Requirement: Idempotent runs
A second run of any playbook against a host it already configured SHALL report no changes.

#### Scenario: Re-run
- **WHEN** the operator runs the same playbook twice in a row
- **THEN** the second run reports `changed=0`
