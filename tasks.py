"""Task runner for ansible-homeassistant.

Every check CI performs is a task here, so CI and a local machine run the
same commands. Run with ``uv run invoke <task>``; the inventory, ``become``
and the interpreter come from ``ansible.cfg``.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from invoke import Context, Exit, task

ROOT = Path(__file__).parent.resolve()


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
    c.run("ansible-galaxy collection install -r requirements.yml", pty=True)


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
    c.run("ansible-lint", pty=True)
    for playbook in sorted((ROOT / "playbooks").glob("*.yml")):
        c.run(
            f"ansible-playbook --syntax-check {playbook.relative_to(ROOT)}",
            pty=True,
        )


@task
def test(c: Context) -> None:
    """Run the host agent's unit tests.

    Configured in pyproject.toml ([tool.pytest.ini_options]). They need
    neither the Pi nor a broker nor D-Bus: those are replaced by fakes.
    """
    c.run("pytest", pty=True)
