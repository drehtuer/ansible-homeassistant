#!/bin/sh
# Installed by Ansible (role: network). Restarts avahi when it announces
# another name than the host's own, e.g. "host-2" after a name conflict.
set -eu

want=$(uname -n)
want=${want%%.*}

# busctl prints: s "name"
reply=$(busctl call org.freedesktop.Avahi / org.freedesktop.Avahi.Server GetHostName)
have=${reply#s \"}
have=${have%\"}

# mDNS names are case-insensitive.
if [ "$(echo "$have" | tr '[:upper:]' '[:lower:]')" != \
     "$(echo "$want" | tr '[:upper:]' '[:lower:]')" ]; then
    # <5>: journal priority "notice", which LogLevelMax lets through.
    echo "<5>avahi announces $have.local instead of $want.local; restarting it"
    systemctl restart avahi-daemon.service
fi
