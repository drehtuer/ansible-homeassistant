#!/usr/bin/env bash
# Prepares what devcontainer.json mounts for KeePass. Runs on the host as
# the initializeCommand, before the container starts.
#
# ~/.keepass-ansible-homeassistant: the folder with the database.
# - KEEPASS_HOMEASSISTANT_DIR set to a folder: becomes a link to it. Setting
#   it once is enough; the link stays.
# - Not set, and no link yet: an empty folder, so the container starts on a
#   machine without the database.
# A non-empty folder there is never replaced.
#
# ~/.keepass-yogsothoth: the file with the database's password. Created
# empty if missing, because Docker cannot mount a file that is not there.
set -euo pipefail

link="${HOME}/.keepass-ansible-homeassistant"
password_file="${HOME}/.keepass-yogsothoth"
target="${KEEPASS_HOMEASSISTANT_DIR:-}"

if [[ ! -e "${password_file}" ]]; then
  echo "keepass-dir: ${password_file} is missing; created empty. Put the database's password in it." >&2
  (umask 077 && : > "${password_file}")
fi

if [[ -n "${target}" && ! -d "${target}" ]]; then
  echo "keepass-dir: KEEPASS_HOMEASSISTANT_DIR=${target} is not a folder; ignored" >&2
  target=""
fi

if [[ -n "${target}" ]]; then
  if [[ -d "${link}" && ! -L "${link}" ]]; then
    # An empty folder from an earlier start without the variable.
    rmdir "${link}" 2>/dev/null || {
      echo "keepass-dir: ${link} has files in it; not replaced by a link to ${target}" >&2
      exit 0
    }
  fi
  ln -sfn "${target}" "${link}"
  exit 0
fi

# A dangling link (an unmounted drive) would stop the container.
if [[ -L "${link}" && ! -e "${link}" ]]; then
  echo "keepass-dir: ${link} points to $(readlink "${link}"), which does not exist. Mount it, or set KEEPASS_HOMEASSISTANT_DIR." >&2
  exit 1
fi
mkdir -p "${link}"
