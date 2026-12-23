"""Task runner for ansible-homeassistant.

Every check CI performs is a task here, so CI and a local machine run the
same commands. Run with ``uv run invoke <task>``; the inventory, ``become``
and the interpreter come from ``ansible.cfg``.
"""

from __future__ import annotations

import getpass
import subprocess
import sys
from pathlib import Path

from invoke import Context, Exit, task

ROOT = Path(__file__).parent.resolve()
sys.path.insert(0, str(ROOT / "scripts"))

import keepass  # noqa: E402

# Linting decrypts nothing, so CI and a machine without the KeePass database
# can do it; Ansible still insists on some password.
NO_VAULT = {
    "ANSIBLE_VAULT_PASSWORD_FILE": str(
        ROOT / "tests" / "data" / "placeholder-vault-password"
    )
}


def attached(*cmd: str) -> None:
    """Run a command attached to this terminal and fail like it did.

    Not through ``c.run``: Invoke relays the terminal through a pty of its
    own, and SSH host-key prompts behind that relay misbehave. Started
    directly, Ansible talks to the terminal itself.
    """
    result = subprocess.run(cmd, cwd=ROOT, check=False)
    if result.returncode != 0:
        raise Exit(code=result.returncode)


@task
def collections(c: Context) -> None:
    """Install the Ansible collections pinned in requirements.yml.

    Into .ansible/collections, the only collection path ansible.cfg names.
    A collection already there at the pinned version is left alone, so this
    is cheap to run before every task that needs one.
    """
    c.run(
        "ansible-galaxy collection install -r requirements.yml",
        env=NO_VAULT,
        pty=True,
    )


@task
def ping(c: Context) -> None:
    """Check that Ansible reaches the Pi and can run Python there."""
    attached("ansible", "all", "-m", "ansible.builtin.ping")


@task(
    pre=[collections],
    name="run-playbook",
    help={
        "playbook": "Playbook to run, e.g. playbooks/network.yml.",
        "check": "Dry run: change nothing and show the diff.",
    },
)
def run_playbook(
    c: Context, playbook: str = "playbooks/site.yml", check: bool = False
) -> None:
    """Run one playbook against the Pi."""
    if not (ROOT / playbook).is_file():
        raise Exit(f"No such playbook: {playbook}", code=2)
    cmd = ["ansible-playbook", playbook]
    if check:
        cmd += ["--check", "--diff"]
    attached(*cmd)


@task(pre=[collections])
def lint(c: Context) -> None:
    """Lint the YAML and the Ansible content of this repository.

    vendor/ is excluded by the linters' own configuration: the shared roles
    are linted in their own repository. The collections come first: the
    syntax check resolves every module name, community.docker's included.
    """
    c.run("yamllint --strict .", pty=True)
    c.run("ansible-lint", env=NO_VAULT, pty=True)
    for playbook in sorted((ROOT / "playbooks").glob("*.yml")):
        c.run(
            f"ansible-playbook --syntax-check {playbook.relative_to(ROOT)}",
            env=NO_VAULT,
            pty=True,
        )


@task
def test(c: Context) -> None:
    """Run the host agent's unit tests.

    Configured in pyproject.toml ([tool.pytest.ini_options]). They need
    neither the Pi nor a broker nor D-Bus: those are replaced by fakes.
    """
    c.run("pytest", pty=True)


@task(name="keepass-init")
def keepass_init(c: Context) -> None:
    """Create the KeePass database, with a new vault password in it.

    Once per repository; it never touches an existing database.
    """
    try:
        keepass.create()
    except keepass.SecretsError as error:
        keepass.fail(error)
    print(f"created {keepass.DATABASE}")


@task(
    name="keepass-sync",
    help={"check": "Change nothing; fail if KeePass is out of date."},
)
def keepass_sync(c: Context, check: bool = False) -> None:
    """Mirror every vaulted value and file of the repository into KeePass."""
    try:
        current = keepass.sync(check=check)
    except keepass.SecretsError as error:
        keepass.fail(error)
    if current:
        print("KeePass is up to date")
    elif check:
        raise Exit("KeePass is out of date; run `invoke keepass-sync`", code=1)


@task(
    name="set-secret",
    help={
        "name": "Variable to set, e.g. home_assistant_fritzbox_password.",
        "file": "YAML file it belongs in.",
        "generate": "Generate a password instead of asking for the value.",
    },
)
def set_secret(
    c: Context,
    name: str,
    file: str = "host_vars/yogsothoth.yml",
    generate: bool = False,
) -> None:
    """Vault-encrypt one variable into a file and mirror it into KeePass."""
    path = (ROOT / file).resolve()
    if not path.is_file() or not path.is_relative_to(ROOT):
        raise Exit(f"No such file in this repository: {file}", code=2)
    try:
        value = keepass.generate() if generate else getpass.getpass(f"{name}: ")
        keepass.set_secret(path, name, value)
        keepass.sync()
    except keepass.SecretsError as error:
        keepass.fail(error)
