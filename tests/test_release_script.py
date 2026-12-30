"""The release script is the only way a tag is made, so its refusals are tested."""

from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts/release.py"
GIT = shutil.which("git") or "git"


def _module():
    spec = importlib.util.spec_from_file_location("demurly_release", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def release():
    return _module()


def _floor(module) -> int:
    """The test-count floor the repository currently records."""
    return int((module.ROOT / ".test-count").read_text(encoding="utf-8").strip())


def _green(module, monkeypatch) -> None:
    monkeypatch.setattr(module, "tree_is_clean", lambda _root=None: True)
    monkeypatch.setattr(module, "package_version", lambda: "1.4.0")
    monkeypatch.setattr(module, "module_version", lambda: "1.4.0")
    monkeypatch.setattr(module, "changelog_version", lambda: "1.4.0")
    monkeypatch.setattr(module, "tag_exists", lambda _tag: False)
    monkeypatch.setattr(module, "GATES", ())
    # The floor lives in the repository and rises with the suite, so a test that
    # wants a green run has to clear it rather than guess a number.
    monkeypatch.setattr(module, "test_count", lambda: _floor(module) + 1)


def test_a_dirty_tree_is_refused(release, monkeypatch) -> None:
    _green(release, monkeypatch)
    monkeypatch.setattr(release, "tree_is_clean", lambda _root=None: False)
    with pytest.raises(release.Refused) as refused:
        release.check("1.4.0")
    assert "uncommitted" in str(refused.value)


@pytest.mark.parametrize(
    "attribute",
    ["package_version", "module_version", "changelog_version"],
)
def test_a_version_that_disagrees_is_refused(release, monkeypatch, attribute) -> None:
    _green(release, monkeypatch)
    monkeypatch.setattr(release, attribute, lambda: "1.3.9")
    with pytest.raises(release.Refused) as refused:
        release.check("1.4.0")
    assert "1.3.9" in str(refused.value)


def test_an_existing_tag_is_never_recreated(release, monkeypatch) -> None:
    _green(release, monkeypatch)
    monkeypatch.setattr(release, "tag_exists", lambda _tag: True)
    with pytest.raises(release.Refused) as refused:
        release.check("1.4.0")
    assert "never retagged" in str(refused.value)


def test_a_red_gate_is_refused(release, monkeypatch) -> None:
    _green(release, monkeypatch)
    monkeypatch.setattr(
        release, "GATES", (("tests", (sys.executable, "-c", "raise SystemExit(1)")),)
    )
    with pytest.raises(release.Refused) as refused:
        release.check("1.4.0")
    assert "tests gate" in str(refused.value)


def test_a_dry_run_checks_everything_and_writes_no_tag(release, monkeypatch) -> None:
    _green(release, monkeypatch)
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(release, "_run", lambda *command: calls.append(command) or "")
    assert release.release("1.4.0", dry_run=True) == "would tag v1.4.0 (dry run)"
    # The only command a dry run may issue is reading the commit it would tag.
    assert all(command[1:3] == ("rev-parse", "HEAD") for command in calls), calls
    assert not any(command[1] == "tag" for command in calls), calls


def test_the_script_is_the_only_tag_path_and_it_says_so(release) -> None:
    assert "the one way a version tag is made" in release.__doc__.lower()


def test_a_release_that_drops_tests_is_refused(release, monkeypatch) -> None:
    """The floor is the point: a release does not quietly lose a file of tests."""
    _green(release, monkeypatch)
    monkeypatch.setattr(release, "test_count", lambda: 1)
    with pytest.raises(release.Refused) as refused:
        release.check("1.4.0")
    assert "floor" in str(refused.value)


def _tiny_repo(root: Path) -> None:
    """A repository with one committed file, for the cleanliness guard."""
    import subprocess

    subprocess.run((GIT, "init", "-q"), cwd=root, check=True)  # noqa: S603 - fixed git command, no input
    subprocess.run((GIT, "config", "user.email", "t@example.invalid"), cwd=root, check=True)  # noqa: S603 - fixed git command, no input
    subprocess.run((GIT, "config", "user.name", "Test"), cwd=root, check=True)  # noqa: S603 - fixed git command, no input
    (root / "file.txt").write_text("one\n", encoding="utf-8")
    subprocess.run((GIT, "add", "file.txt"), cwd=root, check=True)  # noqa: S603 - fixed git command, no input
    subprocess.run((GIT, "commit", "-qm", "one"), cwd=root, check=True)  # noqa: S603 - fixed git command, no input


def test_a_clean_tree_reads_clean(release, tmp_path: Path) -> None:
    _tiny_repo(tmp_path)
    assert release.tree_is_clean(tmp_path) is True


def test_a_changed_file_is_caught_even_after_its_mtime_moved(release, tmp_path: Path) -> None:
    """A stale stat cache must not let a tag land on uncommitted work."""
    import os

    _tiny_repo(tmp_path)
    target = tmp_path / "file.txt"
    target.write_text("two\n", encoding="utf-8")
    # Touch the file so the index stat cache is out of date, the state that makes
    # `git status` answer from the cache instead of the content.
    os.utime(target, None)
    assert release.tree_is_clean(tmp_path) is False


def test_a_staged_change_is_caught(release, tmp_path: Path) -> None:
    import subprocess

    _tiny_repo(tmp_path)
    (tmp_path / "file.txt").write_text("three\n", encoding="utf-8")
    subprocess.run((GIT, "add", "file.txt"), cwd=tmp_path, check=True)  # noqa: S603 - fixed git command, no input
    assert release.tree_is_clean(tmp_path) is False
