"""The mirror of vaulted secrets (scripts/keepass.py), without KeePass."""

import subprocess

import keepass
import pytest
import yaml
from ansible.parsing.vault import VaultLib, VaultSecret


@pytest.fixture
def library():
    return VaultLib([("default", VaultSecret(b"test"))])


def block(library, text, indent="  "):
    lines = library.encrypt(text).decode().splitlines()
    return "!vault |\n" + "\n".join(indent + line for line in lines) + "\n"


def test_repository_secrets(tmp_path, library):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "vars.yml").write_text(
        "plain: x\n"
        f"top: {block(library, 'one')}"
        f"nested:\n  users:\n    - name: a\n      pw: {block(library, 'two', ' ' * 8)}"
        f"key: {block(library, 'line 1' + chr(10) + 'line 2')}"
    )
    (tmp_path / "file.aes256").write_bytes(library.encrypt(b"\0binary"))
    (tmp_path / "vendor").mkdir()
    (tmp_path / "vendor" / "other.aes256").write_bytes(library.encrypt(b"no"))

    values, files = keepass.repository_secrets(library, tmp_path)

    assert values == {
        "vars.yml/top": "one",
        "vars.yml/nested.users[0].pw": "two",
    }
    assert files == {
        "vars.yml/key": b"line 1\nline 2",
        "file.aes256": b"\0binary",
    }


def test_set_secret_replaces_only_its_variable(tmp_path, library, monkeypatch):
    database = tmp_path / "db"
    database.touch()
    monkeypatch.setattr(keepass, "DATABASE", database)
    monkeypatch.setattr(keepass, "Database", lambda path: None)
    monkeypatch.setattr(keepass, "vault", lambda database: library)
    path = tmp_path / "vars.yml"
    path.write_text("---\n# comment\na: 1\n")

    keepass.set_secret(path, "secret", "old")
    with path.open("a") as handle:
        handle.write("b: 2\n")
    keepass.set_secret(path, "secret", "new")

    text = path.read_text()
    assert text.startswith("---\n# comment\na: 1\n")
    data = yaml.load(text, keepass.Loader)
    assert (data["a"], data["b"]) == (1, 2)
    assert library.decrypt(data["secret"].encode()) == b"new"


@pytest.mark.parametrize(("name", "value"), [("a-b", "x"), ("a", ""), ("a", "x\ny")])
def test_set_secret_refuses(tmp_path, name, value):
    with pytest.raises(keepass.SecretsError):
        keepass.set_secret(tmp_path / "vars.yml", name, value)


def test_repository_secrets_without_git(tmp_path, library):
    # Like a worktree in a container that lacks the main checkout's .git.
    (tmp_path / ".git").write_text("gitdir: /nonexistent\n")
    with pytest.raises(keepass.SecretsError, match="worktree"):
        keepass.repository_secrets(library, tmp_path)
