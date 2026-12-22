"""The command line and logging."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from pi_agent.__main__ import JournalFormatter, main, read_model


def test_check_config_accepts_a_valid_file(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        '[device]\nname = "pi"\n[bluetooth]\npairing_window = 60\n'
    )
    assert main(["--config", str(path), "--check-config"]) == 0


def test_check_config_rejects_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[mqtt]\nprot = 1883\n")
    assert main(["--config", str(path), "--check-config"]) == 2
    assert "unknown key 'prot'" in capsys.readouterr().err


def test_missing_config(tmp_path: Path) -> None:
    assert (
        main(["--config", str(tmp_path / "nope.toml"), "--check-config"]) == 2
    )


def test_read_model(tmp_path: Path) -> None:
    path = tmp_path / "model"
    path.write_bytes(b"Raspberry Pi 4 Model B Rev 1.5\x00")
    assert read_model(path) == "Raspberry Pi 4 Model B Rev 1.5"
    assert read_model(tmp_path / "missing") == ""


@pytest.mark.parametrize(
    ("level", "prefix"),
    [
        (logging.ERROR, "<3>"),
        (logging.WARNING, "<4>"),
        (logging.INFO, "<6>"),
        (logging.DEBUG, "<7>"),
    ],
)
def test_journal_priorities(level: int, prefix: str) -> None:
    record = logging.LogRecord(
        "pi_agent", level, __file__, 1, "hello", (), None
    )
    line = JournalFormatter("%(name)s: %(message)s").format(record)
    assert line == f"{prefix}pi_agent: hello"
