# Proposal

## Why

Setting Home Assistant up from Ansible needs credentials, and this
repository has no place for them. The owner's `ansible-drehtuer` repository
keeps secrets vaulted in git and mirrored in KeePass; this one follows it.

## What Changes

- A Dev Container: the shared `ansible` build container plus
  `keepassxc-cli`. The folder with the KeePass database is mounted through a
  link in the home directory, so no machine-specific path is in the repository.
- `yogsothoth.kdbx` holds the Ansible Vault password and a readable copy of
  every vaulted value and file, in groups that follow the repository's paths.
- `invoke` tasks create the database, set a secret and mirror the repository.
- Linting and tests keep working without any secret.

## Capabilities

### New Capabilities

- `secrets`: where secrets live, how they are encrypted and mirrored.

### Modified Capabilities

None.

## Impact

- New `.devcontainer/`, `scripts/`, `tests/test_keepass.py`; `ansible.cfg`,
  `tasks.py` and the pre-commit hook changed.
- Playbooks need `keepassxc-cli`, so they run in the Dev Container.
- Used first by `add-home-assistant` for the owner account.
