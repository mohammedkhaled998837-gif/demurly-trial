"""The version a reviewer reads first: tag, changelog, package and CLI agree."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from demurly.cli.main import main
from demurly.specs.version import __version__

ROOT = Path(__file__).resolve().parent.parent


def _changelog_version() -> str:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(r"^## \[(\d+\.\d+\.\d+)\]", text, flags=re.MULTILINE)
    assert match is not None, "the changelog carries no released version"
    return match.group(1)


def _packaged_version() -> str:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version = "([^"]+)"', text, flags=re.MULTILINE)
    assert match is not None
    return match.group(1)


def test_the_package_version_is_the_released_one() -> None:
    assert __version__ == _changelog_version()


def test_the_packaged_version_is_the_released_one() -> None:
    assert _packaged_version() == _changelog_version()


def test_the_cli_prints_the_package_version(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--version"]) == 0
    assert __version__ in capsys.readouterr().out


def test_the_doctor_names_the_version_it_checked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = tmp_path / "ledger.db"
    assert main(["--db", str(database), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(database), "doctor"]) == 0
    assert f"version\t{__version__}" in capsys.readouterr().out
