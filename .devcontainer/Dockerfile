# syntax=docker/dockerfile:1
#
# The Dev Container: the shared `ansible` build container
# (https://github.com/drehtuer/BuildContainers) plus keepassxc-cli, which
# reads and writes the KeePass database with this repository's secrets.
# Ansible and the linters come from uv.lock. Renovate moves the digest.
FROM ghcr.io/drehtuer/ansible:latest@sha256:5100d88f3616a3b670911cf6d1fb4cd9d814310be2f0137156e9e836b2bb4b3c

USER root
ARG DEBIAN_FRONTEND=noninteractive

# -minimal: without browser integration and network features; the CLI is
# the same. Not pinned: a rebuild picks up Ubuntu's security updates.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install -y --no-install-recommends keepassxc-minimal \
 && rm -rf /var/lib/apt/lists/*

USER builder
