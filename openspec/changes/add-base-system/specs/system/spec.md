# Spec Delta

## Purpose

Host-wide settings every service on the Pi relies on: the same base tools as the owner's other machines, an up-to-date system, logs that survive a reboot for debugging, and a lean stock image.

## ADDED Requirements

### Requirement: Persistent, size-capped journal
The systemd journal SHALL be stored on disk so logs survive a reboot, and its disk usage SHALL be capped by a configurable limit.

#### Scenario: Debugging after a crash
- **WHEN** the host has rebooted after a failure
- **THEN** `journalctl --boot=-1` shows the log of the previous boot

#### Scenario: Journal growth
- **WHEN** the journal reaches the configured limit
- **THEN** the oldest entries are removed and usage stays within the limit

### Requirement: Same base tools as the other machines
The host SHALL get the base and shell packages that `ansible-workstation` defines, so the command-line tools on the Pi match the owner's other machines.

#### Scenario: Package added to the shared list
- **GIVEN** a package was added to `ansible-workstation`'s base packages
- **WHEN** the submodule is moved to that commit and the system playbook runs
- **THEN** the package is installed on the Pi

### Requirement: chezmoi installed, dotfiles applied by hand
chezmoi SHALL be installed, and playbooks SHALL NOT apply dotfiles or create user configuration that the chezmoi repository manages; `README.adoc` SHALL point to the chezmoi repository's installer as the step after the first playbook run.

#### Scenario: After the system playbook
- **WHEN** the operator logs in after the system playbook ran
- **THEN** `chezmoi --version` works and the home directory contains no dotfiles placed by Ansible

### Requirement: Packages current on every run
Each run of the system playbook SHALL refresh the package lists and SHALL upgrade installed packages without removing any, so a freshly imaged host and a long-running one end up on the same package versions.

#### Scenario: Rebuild from an older image
- **WHEN** the system playbook runs on a host written from an older Imager image
- **THEN** installed packages are upgraded to the current versions in the configured repositories

### Requirement: Lean stock image
snapd SHALL be removed and kept from being reinstalled, and cloud-init SHALL be disabled once the first boot has completed, so neither uses memory or changes configuration later.

#### Scenario: After the system playbook and a reboot
- **WHEN** the operator lists running services
- **THEN** neither snapd nor any cloud-init service has run on that boot

#### Scenario: Network configuration after a reboot
- **GIVEN** a playbook changed the network configuration
- **WHEN** the host reboots
- **THEN** cloud-init does not regenerate or overwrite it

### Requirement: Reboot only when required
The system playbook SHALL reboot the host only when an upgrade or a configuration change requires it, and SHALL wait until the host is reachable again before continuing.

#### Scenario: Kernel upgrade
- **WHEN** an upgrade installs a new kernel or firmware
- **THEN** the host reboots once and the run continues after it is back
