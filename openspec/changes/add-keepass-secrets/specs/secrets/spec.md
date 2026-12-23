# Spec Delta

## Purpose

Defines how private data is kept: encrypted with Ansible Vault in the repository, and readable in a KeePass database outside it.

## ADDED Requirements

### Requirement: Nothing private unencrypted in git
Passwords, tokens, private keys and private data such as the home's location SHALL be committed only encrypted with Ansible Vault.

#### Scenario: A password for a role
- **WHEN** a role needs a password
- **THEN** the repository holds it as an inline `!vault` value or a vault-encrypted file

### Requirement: Vault password in KeePass only
The vault password SHALL be the entry `encryption/ansible-vault` of the KeePass database, and Ansible SHALL read it from there on each run. It SHALL NOT be stored in the repository's folder.

#### Scenario: Running a playbook
- **WHEN** a playbook runs in the Dev Container
- **THEN** vaulted values are decrypted without a prompt

### Requirement: Every secret mirrored in KeePass
Every vaulted value and file SHALL also be in the KeePass database, in groups that follow the repository's paths: an inline value as the entry `<file>/<key path>`, a file as an entry at its own path with the decrypted content attached.

#### Scenario: Looking up a value
- **WHEN** the Home Assistant owner's password is needed without Ansible
- **THEN** it is the entry `host_vars/yogsothoth.yml/home_assistant_owner_password`

#### Scenario: Mirror out of date
- **GIVEN** a vaulted value was changed by hand
- **WHEN** `invoke keepass-sync --check` runs
- **THEN** it names the entry and fails, and changes nothing

### Requirement: Database written by KeePassXC
The database SHALL be created and changed only with `keepassxc-cli`, and SHALL open in KeePass on Windows.

#### Scenario: Opening on Windows
- **WHEN** the database is opened in KeePass 2 after a change made by the tasks
- **THEN** it opens and shows every entry and attachment

### Requirement: No machine-specific path
The repository SHALL NOT name the folder that holds the database; the Dev Container SHALL mount a link in the home directory, made from `KEEPASS_HOMEASSISTANT_DIR`.

#### Scenario: Another machine
- **WHEN** the variable names another folder on another machine
- **THEN** the Dev Container uses the database there without a change to the repository

### Requirement: Checks need no secret
`invoke lint` and `invoke test` SHALL work without the KeePass database.

#### Scenario: CI
- **WHEN** the lint workflow runs on GitHub
- **THEN** it passes without any secret
