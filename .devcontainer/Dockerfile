# syntax=docker/dockerfile:1
#
# The Dev Container: the shared `ansible` build container
# (https://github.com/drehtuer/BuildContainers) plus keepassxc-cli, which
# reads and writes the KeePass database with this repository's secrets.
# Ansible and the linters come from uv.lock. Renovate moves the digest.
FROM ghcr.io/drehtuer/ansible:latest@sha256:a75bdc95efe94e1c1e19cffa682b254f7a26304b73b0176a250fea2c54728b09

USER root
ARG DEBIAN_FRONTEND=noninteractive

# -minimal: without browser integration and network features; the CLI is
# the same. Not pinned: a rebuild picks up Ubuntu's security updates.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install -y --no-install-recommends keepassxc-minimal \
 && rm -rf /var/lib/apt/lists/*

USER builder
