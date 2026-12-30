"""Audit what a user actually installs, not the toolchain this repo is built with.

`pip-audit -r requirements.lock` lets the audit tool's own resolver walk into the
development toolchain, so a CVE in a dev-only package turns the build red for
something no user ever installs. This script audits the runtime lock on its own,
with `--no-deps`, and refuses when the lock has drifted from what `pyproject.toml`
declares.

A finding here is a finding to fix: raise the pin, or record the skip beside the
line with the advisory and the reason. Nothing is made non-blocking.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"
LOCK = ROOT / "requirements.lock"

SEPARATORS = ("[", ">", "<", "=", "!", "~", " ", ";")
QUOTES = "\"'"


def _name_of(requirement: str) -> str:
    """The distribution name of a PEP 508 requirement string."""
    head = requirement.strip()
    for separator in SEPARATORS:
        head = head.split(separator)[0]
    return head.strip().lower().replace("_", "-")


def declared_runtime() -> set[str]:
    """The distributions `pyproject.toml` declares for the package's own runtime."""
    text = PYPROJECT.read_text(encoding="utf-8")
    block = text.split("dependencies = [", 1)[1].split("]", 1)[0]
    parts = [part.strip().strip(QUOTES) for part in block.split(",")]
    names = {_name_of(part) for part in parts if part.strip(QUOTES)}
    return {name for name in names if name}


def locked_runtime() -> dict[str, str]:
    """The pinned runtime requirements, name to line."""
    pinned: dict[str, str] = {}
    for raw in LOCK.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "==" not in line:
            continue
        pinned[_name_of(line)] = line
    return pinned


def main() -> int:
    declared = declared_runtime()
    locked = locked_runtime()
    missing = sorted(declared - set(locked))
    if missing:
        print("requirements.lock is missing runtime dependencies: " + ", ".join(missing))
        return 1
    if not locked:
        print("no runtime dependencies declared; nothing to audit")
        return 0
    print("runtime set: " + ", ".join(sorted(locked)))
    command = [sys.executable, "-m", "pip_audit", "-r", str(LOCK), "--no-deps", "--strict"]
    return subprocess.call(command)  # noqa: S603 - a fixed command, never a shell


if __name__ == "__main__":
    raise SystemExit(main())
