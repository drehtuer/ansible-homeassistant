"""Keep the repository's secrets in KeePass, through keepassxc-cli only.

No Python KeePass library: pykeepass wrote databases that KeePass on
Windows could not open.

The database mirrors the repository. An inline ``!vault`` value is the entry
``<file>/<key path>``; a vault-encrypted file is an entry at its own path,
with the decrypted content attached under the file's name. The vault
password is ``encryption/ansible-vault``.

Changes are made on a local copy, which is read back before it replaces the
database, so an interrupted run or a synchronising folder never sees a half
written file. Run through ``invoke`` (tasks.py).
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml
from ansible.parsing.vault import VaultLib, VaultSecret

ROOT = Path(__file__).resolve().parent.parent
FOLDER = Path.home() / ".keepass-ansible-homeassistant"
DATABASE = FOLDER / "yogsothoth.kdbx"
PASSWORD_FILE = Path.home() / ".keepass-yogsothoth"
VAULT_ENTRY = "encryption/ansible-vault"
VAULT_HEADER = b"$ANSIBLE_VAULT;"
# Not this repository's content.
SKIP = ("vendor/", "openspec/")


class SecretsError(Exception):
    """Something the user has to put right; shown without a traceback."""


def cli(*args: str | Path, stdin: str = "") -> bytes:
    """Run keepassxc-cli. Secrets go through stdin, never the arguments."""
    try:
        result = subprocess.run(
            ["keepassxc-cli", *map(str, args)],
            input=stdin.encode(),
            capture_output=True,
            check=False,
        )
    except FileNotFoundError:
        raise SecretsError("keepassxc-cli not found; run this in the Dev Container") from None
    if result.returncode != 0:
        detail = result.stderr.decode(errors="replace").strip()
        raise SecretsError(f"keepassxc-cli {args[0]} failed: {detail}")
    return result.stdout


def master_password() -> str:
    """Read the database's password."""
    try:
        password = PASSWORD_FILE.read_text().rstrip("\r\n")
    except FileNotFoundError:
        password = ""
    if not password:
        raise SecretsError(f"{PASSWORD_FILE} is missing or empty")
    return password


class Database:
    """A KeePass database, read once and changed through keepassxc-cli."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.password = master_password()
        self.groups: set[str] = set()
        self.values: dict[str, str] = {}
        self.attachments: dict[str, set[str]] = {}
        root = ET.fromstring(self.run("export", "--format", "xml"))
        recycle_bin = root.findtext("Meta/RecycleBinUUID")
        top = root.find("Root/Group")
        if top is None:
            raise SecretsError(f"{path} has no root group")
        self._read(top, "", recycle_bin)

    def _read(self, group: ET.Element, prefix: str, skip: str | None) -> None:
        for entry in group.findall("Entry"):
            fields = {s.findtext("Key"): s.findtext("Value") or "" for s in entry.findall("String")}
            name = prefix + fields.get("Title", "")
            self.values[name] = fields.get("Password", "")
            self.attachments[name] = {b.findtext("Key") or "" for b in entry.findall("Binary")}
        for child in group.findall("Group"):
            if skip and child.findtext("UUID") == skip:
                continue
            name = prefix + (child.findtext("Name") or "")
            self.groups.add(name)
            self._read(child, name + "/", skip)

    def run(
        self, command: str, *args: str, options: tuple[str, ...] = (), stdin: str = ""
    ) -> bytes:
        """Run one command on this database."""
        # `export` takes its options before the database like all others.
        if command == "export":
            options, args = args, ()
        return cli(
            command,
            "--quiet",
            *options,
            self.path,
            *args,
            stdin=f"{self.password}\n{stdin}",
        )

    def attachment(self, entry: str, name: str) -> bytes | None:
        """Return an attachment's content, or None if there is none."""
        if name not in self.attachments.get(entry, ()):
            return None
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "attachment"
            self.run("attachment-export", entry, name, str(target))
            return target.read_bytes()

    def _make_groups(self, entry: str) -> None:
        parts = entry.split("/")[:-1]
        for depth in range(1, len(parts) + 1):
            group = "/".join(parts[:depth])
            if group not in self.groups:
                self.run("mkdir", group)
                self.groups.add(group)

    def set_value(self, entry: str, value: str) -> None:
        """Add an entry or change its password."""
        self._make_groups(entry)
        command = "edit" if entry in self.values else "add"
        self.run(
            command,
            entry,
            options=("--password-prompt",),
            stdin=f"{value}\n{value}\n",
        )
        self.values[entry] = value

    def set_attachment(self, entry: str, name: str, content: bytes) -> None:
        """Attach content to an entry, which is added if needed."""
        self._make_groups(entry)
        if entry not in self.values:
            self.run("add", entry)
            self.values[entry] = ""
        # TemporaryDirectory is 0700.
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "attachment"
            source.write_bytes(content)
            self.run(
                "attachment-import",
                entry,
                name,
                str(source),
                options=("--force",),
            )
        self.attachments.setdefault(entry, set()).add(name)


def digest(path: Path) -> str:
    """Return a file's checksum."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def install(copy: Path, expected: str | None) -> None:
    """Put a changed copy in place of the database."""
    current = digest(DATABASE) if DATABASE.exists() else None
    if current != expected:
        raise SecretsError(f"{DATABASE} was changed meanwhile; run this again")
    staged = DATABASE.with_name(f".{DATABASE.name}.new")
    shutil.copyfile(copy, staged)
    with staged.open("rb") as handle:
        os.fsync(handle.fileno())
    if digest(staged) != digest(copy):
        staged.unlink()
        raise SecretsError(f"writing to {FOLDER} failed; database unchanged")
    staged.replace(DATABASE)


def create() -> None:
    """Create the database with a new vault password in it."""
    if not FOLDER.is_dir():
        raise SecretsError(f"{FOLDER} does not exist")
    if DATABASE.exists():
        raise SecretsError(f"{DATABASE} exists already; nothing done")
    password = master_password()
    vault_password = generate(64)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / DATABASE.name
        cli(
            "db-create",
            "--quiet",
            "--set-password",
            copy,
            stdin=f"{password}\n{password}\n",
        )
        Database(copy).set_value(VAULT_ENTRY, vault_password)
        if Database(copy).values.get(VAULT_ENTRY) != vault_password:
            raise SecretsError("the new database does not read back")
        install(copy, None)


def generate(length: int = 32) -> str:
    """Generate a password of letters and digits."""
    options = ("--length", str(length), "--lower", "--upper", "--numeric")
    return cli("generate", *options, "--every-group").decode().strip()


def vault(database: Database) -> VaultLib:
    """Return Ansible Vault with the password from the database."""
    password = database.values.get(VAULT_ENTRY)
    if not password:
        raise SecretsError(f"{DATABASE} has no entry {VAULT_ENTRY}")
    return VaultLib([("default", VaultSecret(password.encode()))])


class Vaulted(str):
    """An inline ``!vault`` value."""


class Loader(yaml.SafeLoader):
    """YAML with Ansible's tags."""


Loader.add_constructor("!vault", lambda loader, node: Vaulted(loader.construct_scalar(node)))
Loader.add_constructor("!unsafe", lambda loader, node: loader.construct_scalar(node))


def vaulted_values(data: Any, path: str = "") -> Iterator[tuple[str, str]]:
    """Yield the key path and ciphertext of every inline vault value."""
    if isinstance(data, Vaulted):
        yield path, str(data)
    elif isinstance(data, dict):
        for key, value in data.items():
            yield from vaulted_values(value, f"{path}.{key}" if path else str(key))
    elif isinstance(data, list):
        for index, value in enumerate(data):
            yield from vaulted_values(value, f"{path}[{index}]")


def repository_secrets(
    library: VaultLib, root: Path = ROOT
) -> tuple[dict[str, str], dict[str, bytes]]:
    """Decrypt every inline value and every vaulted file."""
    result = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.decode(errors="replace").strip()
        raise SecretsError(
            f"git cannot list the repository's files: {detail}\n"
            "In a git worktree the Dev Container needs the main checkout's .git mounted; "
            'see README.adoc, "Secrets". A value already written to a file is kept: '
            "run `invoke keepass-sync` afterwards."
        )
    listed = result.stdout.decode().split("\0")
    values: dict[str, str] = {}
    files: dict[str, bytes] = {}
    for name in sorted(set(filter(None, listed))):
        path = root / name
        if name.startswith(SKIP) or not path.is_file():
            continue
        content = path.read_bytes()
        if content.startswith(VAULT_HEADER):
            files[name] = library.decrypt(content)
        elif path.suffix in {".yml", ".yaml"} and b"!vault" in content:
            for document in yaml.load_all(content, Loader):  # noqa: S506
                for key, ciphertext in vaulted_values(document):
                    plain = library.decrypt(ciphertext.encode())
                    # The CLI reads a password as one line.
                    if b"\n" in plain:
                        files[f"{name}/{key}"] = plain
                    else:
                        values[f"{name}/{key}"] = plain.decode()
    return values, files


def sync(check: bool = False) -> bool:
    """Bring KeePass in line with the repository; return whether it was.

    Entries the repository no longer has are named, never deleted.
    """
    if not DATABASE.exists():
        raise SecretsError(f'{DATABASE} not found; see README.adoc, "Secrets"')
    before = digest(DATABASE)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / DATABASE.name
        shutil.copyfile(DATABASE, copy)
        database = Database(copy)
        values, files = repository_secrets(vault(database))
        stale_values = {k: v for k, v in values.items() if database.values.get(k) != v}
        stale_files = {
            k: v for k, v in files.items() if database.attachment(k, k.rsplit("/", 1)[-1]) != v
        }
        for entry in sorted(stale_values | stale_files):
            print(f"{'differs' if check else 'updated'}: {entry}")
        for entry in sorted(database.values.keys() - values.keys() - files.keys() - {VAULT_ENTRY}):
            print(f"only in KeePass, left alone: {entry}")
        if check or not (stale_values or stale_files):
            return not (stale_values or stale_files)
        for entry, value in stale_values.items():
            database.set_value(entry, value)
        for entry, content in stale_files.items():
            database.set_attachment(entry, entry.rsplit("/", 1)[-1], content)
        written = Database(copy)
        if any(written.values.get(k) != v for k, v in values.items()) or any(
            written.attachment(k, k.rsplit("/", 1)[-1]) != v for k, v in files.items()
        ):
            raise SecretsError("the changed database does not read back; unchanged")
        install(copy, before)
    return False


def set_secret(path: Path, name: str, value: str) -> None:
    """Write a top-level variable of a YAML file as an inline vault value."""
    if not name.isidentifier():
        raise SecretsError(f"{name} is not a variable name")
    if not value or "\n" in value:
        raise SecretsError("the value must be one line and not empty")
    if not DATABASE.exists():
        raise SecretsError(f'{DATABASE} not found; see README.adoc, "Secrets"')
    ciphertext = vault(Database(DATABASE)).encrypt(value).decode()
    block = [f"{name}: !vault |"] + [f"  {x}" for x in ciphertext.splitlines()]
    lines = path.read_text().splitlines()
    start = next((i for i, x in enumerate(lines) if x.startswith(f"{name}:")), None)
    if start is None:
        lines += ["", *block]
    else:
        end = start + 1
        while end < len(lines) and lines[end].startswith(" "):
            end += 1
        lines[start:end] = block
    path.write_text("\n".join(lines) + "\n")


def fail(error: SecretsError) -> None:
    """Report an error and stop."""
    sys.exit(f"keepass: {error}")
