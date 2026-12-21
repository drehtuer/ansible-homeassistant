# Spec Delta

## Purpose

Defines how the repository's Ansible toolchain is installed, how playbooks and checks are run, and which checks gate a pull request.

## ADDED Requirements

### Requirement: Toolchain locked in the repository
The Python toolchain (ansible-core 2.22, ansible-lint, yamllint, invoke, prek) SHALL be declared in `pyproject.toml` and locked in `uv.lock`, and SHALL be installed with `uv sync --frozen`. The interpreter version SHALL be named in `.python-version`.

#### Scenario: Fresh checkout
- **WHEN** an operator runs `uv sync --frozen` in a fresh clone
- **THEN** `ansible-playbook`, `ansible-lint`, `yamllint` and `invoke` are available from `.venv` at the locked versions

### Requirement: General-purpose roles come from ansible-workstation
The repository SHALL use the `base`, `shell`, `chezmoi` and `docker` roles of `ansible-workstation` unchanged, from a git submodule pinned to a commit, and SHALL NOT keep copies of them. A new commit of `ansible-workstation` SHALL reach the Pi only when the submodule is moved in this repository.

#### Scenario: Change in ansible-workstation
- **WHEN** a commit is pushed to `ansible-workstation`
- **THEN** runs from this repository keep using the pinned commit until a pull request here moves the submodule

#### Scenario: Fresh clone
- **WHEN** the operator clones the repository with `--recurse-submodules` and runs `uv sync --frozen`
- **THEN** every role the playbooks reference is present

### Requirement: Shared roles are not linted here
ansible-lint and yamllint SHALL skip the `ansible-workstation` submodule, which is linted in its own repository.

#### Scenario: Lint run
- **WHEN** `invoke lint` runs
- **THEN** it reports only on files of this repository

### Requirement: invoke is the entry point
`tasks.py` SHALL provide `ping`, `run-playbook` and `lint` tasks that supply the inventory and become flags consistently, so the operator never assembles an `ansible-playbook` command line by hand.

#### Scenario: Running one role
- **WHEN** the operator runs `invoke run-playbook --playbook=playbooks/network.yml`
- **THEN** that playbook runs against the inventory with privilege escalation

#### Scenario: Dry run
- **WHEN** the operator adds `--check` to `invoke run-playbook`
- **THEN** the playbook runs in check mode with diff output and changes nothing on the host

### Requirement: Lint gates every pull request
ansible-lint and yamllint SHALL run in prek before a commit and in a CI workflow on every pull request, and a finding SHALL fail the check.

#### Scenario: Lint finding in a pull request
- **WHEN** a pull request adds a task that ansible-lint reports
- **THEN** the lint workflow fails

### Requirement: Managed workflows stay untouched
Workflows that ansible-github manages (`betterleaks`, `claude-review`, `dependency-review`, `docs-check`) SHALL NOT be edited in this repository; repository-specific checks SHALL live in workflows of their own.

#### Scenario: Adding a check
- **WHEN** a new repository-specific CI check is needed
- **THEN** it is added as a new workflow file and the managed workflow files are unchanged
