#!/usr/bin/env bash
# Prints the Ansible Vault password, read from KeePass with keepassxc-cli.
# ansible.cfg names this script as vault_password_file, so Ansible runs it
# itself and the password is never stored in the repository's folder.
set -euo pipefail

db="${HOME}/.keepass-ansible-homeassistant/yogsothoth.kdbx"
password_file="${HOME}/.keepass-yogsothoth"

fail() {
  echo "vault-password: $1 (README.adoc, \"Secrets\")" >&2
  exit 1
}

command -v keepassxc-cli >/dev/null || fail "keepassxc-cli not found; run this in the Dev Container"
[[ -f "${db}" ]] || fail "${db} not found"
[[ -s "${password_file}" ]] || fail "${password_file} is missing or empty"

exec keepassxc-cli show --quiet --show-protected --attributes Password \
  "${db}" encryption/ansible-vault < "${password_file}"
