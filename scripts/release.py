"""The one way a version tag is made.

A tag is a promise that the tree it points at passed every gate, so this script
refuses to write one unless it can prove that itself: a clean tree, the version
number agreeing in `pyproject.toml`, `src/demurly/specs/version.py` and the top
of the CHANGELOG, a tag that does not already exist, and every gate green -
tests, lint, format, types and the security rules. Tags are never moved and
never recreated; a release that needs repair is repaired by the next version.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"
VERSION_FILE = ROOT / "src/demurly/specs/version.py"
CHANGELOG = ROOT / "CHANGELOG.md"

GATES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("lint", (sys.executable, "-m", "ruff", "check", "src", "tests", "scripts", "tools")),
    (
        "format",
        (sys.executable, "-m", "ruff", "format", "--check", "src", "tests", "scripts", "tools"),
    ),
    ("types", (sys.executable, "-m", "mypy", "src")),
    ("security", (sys.executable, "-m", "ruff", "check", "--select", "S", "src")),
    (
        "tests",
        (
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "--cov=demurly",
            "--cov-branch",
            "--cov-fail-under=93",
        ),
    ),
)


class Refused(Exception):
    """A release that cannot be tagged, with the reason a person can act on."""


def git_executable() -> str:
    """The full path of git, so nothing is run through a partial path."""
    found = shutil.which("git")
    if found is None:
        raise Refused("git is not on PATH")
    return found


def _run(*command: str) -> str:
    # Every command is a literal built in this file; nothing here comes from
    # input, so there is no untrusted argument for the shell to interpret.
    result = subprocess.run(  # noqa: S603
        command, cwd=ROOT, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise Refused(f"{' '.join(command)} failed:\n{result.stdout}{result.stderr}")
    return result.stdout


def package_version() -> str:
    """The version `pyproject.toml` declares."""
    match = re.search(r'^version = "([^"]+)"', PYPROJECT.read_text(encoding="utf-8"), re.MULTILINE)
    if match is None:
        raise Refused("pyproject.toml has no version")
    return match.group(1)


def module_version() -> str:
    """The version the package reports at run time."""
    match = re.search(r'"([0-9]+\.[0-9]+\.[0-9]+)"', VERSION_FILE.read_text(encoding="utf-8"))
    if match is None:
        raise Refused("specs/version.py has no version")
    return match.group(1)


def changelog_version() -> str:
    """The newest version section in the CHANGELOG."""
    match = re.search(
        r"^## \[([0-9]+\.[0-9]+\.[0-9]+)\]", CHANGELOG.read_text(encoding="utf-8"), re.M
    )
    if match is None:
        raise Refused("CHANGELOG.md has no version section")
    return match.group(1)


def tag_exists(tag: str) -> bool:
    result = subprocess.run(  # noqa: S603
        (git_executable(), "tag", "--list", tag),
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return bool(result.stdout.strip())


def tree_is_clean(root: Path = ROOT) -> bool:
    """Whether the tree has no change, staged or not, read from the index itself.

    `git status` reads a stat cache that can go stale - a file touched after the
    last status can read as clean while its content differs - and a tag written on
    that answer points at work nobody committed. The index is refreshed first, then
    the working tree and the index are both diffed against HEAD, which is content
    and not cache.
    """
    git = git_executable()
    # A refresh that changes the index exits non-zero; that is the point of it, and
    # the diffs below are what decide.
    subprocess.run(  # noqa: S603
        (git, "update-index", "--refresh"), cwd=root, capture_output=True, check=False
    )
    for arguments in (("diff", "--quiet"), ("diff", "--cached", "--quiet")):
        result = subprocess.run(  # noqa: S603
            (git, *arguments), cwd=root, capture_output=True, check=False
        )
        if result.returncode != 0:
            return False
    return True


def test_count() -> int:
    """How many tests the suite collects right now."""
    output = _run(sys.executable, "-m", "pytest", "--collect-only", "-q")
    return sum(
        int(match.group(1)) for match in re.finditer(r"^tests/.*: (\d+)$", output, re.MULTILINE)
    )


GATE_RECORD = ROOT / ".git" / "demurly-gate-record.json"
RECORD_TTL_SECONDS = 30 * 60


def head_of() -> str:
    """The commit the tree is standing on."""
    return _run(git_executable(), "rev-parse", "HEAD").strip()


def _record_digest(head: str, gates: list[dict[str, object]]) -> str:
    """The fingerprint of a gate record: the commit and the gates that passed."""
    payload = json.dumps({"head": head, "gates": gates}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def write_gate_record() -> Path:
    """Record which gates ran, on which commit, and when."""
    gates = [{"name": name, "ok": True} for name, _ in GATES]
    head = head_of()
    record = {
        "head": head,
        "gates": gates,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "digest": _record_digest(head, gates),
    }
    GATE_RECORD.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return GATE_RECORD


def read_gate_record() -> dict[str, object]:
    """The gate record, refused when it is missing, stale, or about another commit."""
    if not GATE_RECORD.exists():
        raise Refused("no gate record; run the gates first (--gates-only)")
    record = json.loads(GATE_RECORD.read_text(encoding="utf-8"))
    head = head_of()
    if record.get("head") != head:
        raise Refused("the gate record belongs to another commit; run the gates again")
    gates = record.get("gates")
    if not isinstance(gates, list):
        raise Refused("the gate record is malformed; run the gates again")
    expected = [{"name": name, "ok": True} for name, _ in GATES]
    if gates != expected:
        raise Refused("the gate list changed since the record was written; run the gates again")
    if record.get("digest") != _record_digest(head, gates):
        raise Refused("the gate record does not match its own digest; run the gates again")
    finished = datetime.fromisoformat(str(record.get("finished_at")))
    age = (datetime.now(timezone.utc) - finished).total_seconds()
    if age > RECORD_TTL_SECONDS:
        raise Refused(f"the gate record is {int(age)}s old; run the gates again")
    return record


def check(version: str, *, reuse_gates: bool = False) -> None:
    """Every refusal a tag must not be written past."""
    if not tree_is_clean(ROOT):
        raise Refused("the tree has uncommitted changes; commit them first")
    for name, found in (
        ("pyproject.toml", package_version()),
        ("specs/version.py", module_version()),
        ("CHANGELOG.md", changelog_version()),
    ):
        if found != version:
            raise Refused(f"{name} says {found}, not {version}")
    if tag_exists(f"v{version}"):
        raise Refused(f"tag v{version} already exists; a released version is never retagged")
    floor = int((ROOT / ".test-count").read_text(encoding="utf-8").strip())
    collected = test_count()
    if collected < floor:
        raise Refused(
            f"{collected} tests collected, below the floor of {floor}; "
            "a release does not drop tests"
        )
    if reuse_gates:
        read_gate_record()
        return
    for name, command in GATES:
        try:
            _run(*command)
        except Refused as refusal:
            raise Refused(f"{name} gate: {refusal}") from refusal
    write_gate_record()


def release(version: str, *, dry_run: bool, reuse_gates: bool = False) -> str:
    """Run every check, then tag the commit the tree is on."""
    check(version, reuse_gates=reuse_gates)
    if dry_run:
        return f"would tag v{version} (dry run)"
    _run(git_executable(), "tag", "-a", f"v{version}", "-m", f"release {version}")
    bundle = Path(tempfile.gettempdir()) / f"{ROOT.name}.bundle"
    _run(git_executable(), "bundle", "create", str(bundle), "--all", "--quiet")
    return f"tagged v{version}, bundle at {bundle}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version", help="the version to release, such as 1.4.0")
    parser.add_argument("--dry-run", action="store_true", help="run the checks, write no tag")
    parser.add_argument(
        "--gates-only",
        action="store_true",
        help="run the gates and record them, write no tag",
    )
    parser.add_argument(
        "--reuse-gates",
        action="store_true",
        help="use the recorded gates, but only for this commit and this gate list",
    )
    arguments = parser.parse_args(argv)
    try:
        if arguments.gates_only:
            if not tree_is_clean(ROOT):
                raise Refused("the tree has uncommitted changes; commit them first")
            for name, command in GATES:
                try:
                    _run(*command)
                except Refused as refusal:
                    raise Refused(f"{name} gate: {refusal}") from refusal
            print(f"gates recorded at {write_gate_record()}")
            return 0
        print(
            release(
                arguments.version,
                dry_run=arguments.dry_run,
                reuse_gates=arguments.reuse_gates,
            )
        )
    except Refused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
