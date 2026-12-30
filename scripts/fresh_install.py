"""Prove the repository installs and passes from nothing.

A gate that runs in a working tree can pass on an environment somebody built up
over months: an optional extra installed by hand, a dependency at a version the
declared range allows but the code was never run against. This makes a virtual
environment in a temporary directory, installs the package with every optional
extra, and runs the suite inside it.

It needs the network once, to build the environment, so it is a CI-only gate:
it stops the batch, and the release script records that it is not one of the
gates a tag runs on the spot.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"


def extras() -> list[str]:
    """The optional extras a fresh install must carry."""
    text = PYPROJECT.read_text(encoding="utf-8")
    block = text.split("[project.optional-dependencies]", 1)[1].split("\n[", 1)[0]
    return sorted(re.findall(r"^([a-z0-9-]+)\s*=", block, flags=re.MULTILINE))


def install_target() -> str:
    """The package with every extra, as pip takes it."""
    names = extras()
    return f"{ROOT}[{','.join(names)}]" if names else str(ROOT)


def run(python: str, *arguments: str) -> int:
    """Run one command and pass its exit status back."""
    print(f"+ {python} {' '.join(arguments)}")
    return subprocess.call([python, *arguments], cwd=ROOT)  # noqa: S603 - fixed arguments


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="demurly-fresh-") as directory:
        environment = Path(directory) / "venv"
        venv.EnvBuilder(with_pip=True, clear=True).create(environment)
        python = str(environment / "bin" / "python")
        if not Path(python).exists():  # Windows layout
            python = str(environment / "Scripts" / "python.exe")
        if run(python, "-m", "pip", "install", "--quiet", "--upgrade", "pip") != 0:
            return 1
        if run(python, "-m", "pip", "install", "--quiet", install_target()) != 0:
            return 1
        if run(python, "-m", "pip", "install", "--quiet", "pytest") != 0:
            return 1
        print(f"extras installed: {', '.join(extras()) or 'none'}")
        return run(python, "-m", "pytest", "-q")


if __name__ == "__main__":
    raise SystemExit(main())
