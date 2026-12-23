# Tasks

## 1. Dev Container

- [x] 1.1 Add `.devcontainer/` (shared `ansible` image, `keepassxc-minimal`) and `keepass-dir.sh`; verify `devcontainer up` links and mounts the folder

## 2. KeePass and Ansible Vault

- [x] 2.1 Add `scripts/vault-password.sh` and name it in `ansible.cfg`; verify a vaulted variable is decrypted in the Dev Container
- [x] 2.2 Add `scripts/keepass.py` and the tasks `keepass-init`, `keepass-sync` and `set-secret`; verify values with special characters and binary files are mirrored and `--check` reports a difference
- [x] 2.3 Create `yogsothoth.kdbx`; verify KeePass 2.62 on Windows opens it, and opens a database with an attachment
- [x] 2.4 Let linting and tests run without a secret; verify `invoke lint` and `invoke test` pass, also without the database
- [x] 2.5 Document it in `README.adoc`; verify it renders without warnings

## Workflow follow-up

- Archive the change after the pull request is merged and a playbook has run against the Pi with a vaulted value.
