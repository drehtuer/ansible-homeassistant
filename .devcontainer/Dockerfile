# syntax=docker/dockerfile:1
#
# The Dev Container: the shared `ansible` build container
# (https://github.com/drehtuer/BuildContainers) plus keepassxc-cli, which
# reads and writes the KeePass database with this repository's secrets.
# Ansible and the linters come from uv.lock. Renovate moves the digest.
FROM ghcr.io/drehtuer/ansible:latest@sha256:89e94ead673cb4bd91133f7a75acd17364c1925922f984cf7842a409ecabfb4c

USER root
ARG DEBIAN_FRONTEND=noninteractive

# -minimal: without browser integration and network features; the CLI is
# the same. Not pinned: a rebuild picks up Ubuntu's security updates.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install -y --no-install-recommends keepassxc-minimal \
 && rm -rf /var/lib/apt/lists/*

USER builder
