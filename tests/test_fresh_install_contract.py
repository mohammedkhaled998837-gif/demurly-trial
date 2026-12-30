"""The install-from-nothing gate, and the rules that make it meaningful.

The script itself runs in CI, because it needs the network to build an
environment. What can be held here is the contract around it: every optional
extra carries a version range, and the script installs all of them.
"""

from __future__ import annotations

import importlib.util
import os
import re
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"


def _script():
    spec = importlib.util.spec_from_file_location(
        "fresh_install", ROOT / "scripts" / "fresh_install.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _optional_block() -> str:
    text = PYPROJECT.read_text(encoding="utf-8")
    return text.split("[project.optional-dependencies]", 1)[1].split("\n[", 1)[0]


def test_every_optional_dependency_is_bounded() -> None:
    """An open range lets a fresh install pull an API this code never ran against."""
    unbounded = []
    for line in _optional_block().splitlines():
        if "=" not in line or line.strip().startswith("#"):
            continue
        for requirement in re.findall(r'"([^"]+)"', line):
            if "<" not in requirement and "==" not in requirement:
                unbounded.append(requirement)
    assert unbounded == [], unbounded


def test_the_script_installs_every_extra() -> None:
    module = _script()
    names = module.extras()
    assert names, "the package declares no optional extras"
    target = module.install_target()
    for name in names:
        assert name in target


def test_the_script_runs_the_whole_suite() -> None:
    body = (ROOT / "scripts" / "fresh_install.py").read_text(encoding="utf-8")
    assert '"pytest"' in body
    assert "venv" in body


def test_install_and_suite_use_the_new_environment() -> None:
    module = _script()
    executable = "Scripts/python.exe" if os.name == "nt" else "bin/python"

    def make_python(environment: Path) -> None:
        python = environment / executable
        python.parent.mkdir(parents=True)
        python.touch()

    with (
        patch.object(module.venv.EnvBuilder, "create", side_effect=make_python) as create,
        patch.object(module, "run", return_value=0) as run,
    ):
        assert module.main() == 0
    python = str(create.call_args.args[0] / executable)
    assert run.call_count == 4
    assert all(call.args[0] == python for call in run.call_args_list)
    run.assert_called_with(python, "-m", "pytest", "-q")
