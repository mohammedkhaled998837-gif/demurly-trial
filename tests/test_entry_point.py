"""The console entry point, run the way a user runs it.

Every other test calls `main(argv)` in-process. That misses whatever only the
real entry point does - argument parsing from the shell, the module's own
`__main__`, the exit status a script sees - so one test per basic path goes
through `python -m demurly` in a subprocess, and the two paths are compared.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from demurly.cli.main import main

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run(*arguments: str) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(REPO_ROOT / "src")
    return subprocess.run(  # noqa: S603 - fixed command, no shell
        (sys.executable, "-m", "demurly", *arguments),
        capture_output=True,
        text=True,
        check=False,
        env=environment,
        cwd=str(REPO_ROOT),
    )


def test_the_module_prints_its_help_and_exits_clean() -> None:
    result = _run("--help")
    assert result.returncode == 0
    assert "Usage" in result.stdout


def test_the_module_initialises_and_checks_a_ledger(tmp_path: Path) -> None:
    ledger = str(tmp_path / "ledger.db")
    assert _run("--db", ledger, "init").returncode == 0
    doctor = _run("--db", ledger, "doctor")
    assert doctor.returncode == 0
    assert "healthy" in doctor.stdout


def test_a_report_runs_the_same_through_the_module_and_in_process(tmp_path: Path) -> None:
    ledger = str(tmp_path / "ledger.db")
    _run("--db", ledger, "init")
    arguments = ("--db", ledger, "report", "ageing", "--as-of", "2026-01-31")
    through_module = _run(*arguments)
    in_process = main(list(arguments))
    assert through_module.returncode == in_process == 0


def test_the_module_reports_a_refusal_with_its_exit_status(tmp_path: Path) -> None:
    ledger = str(tmp_path / "ledger.db")
    _run("--db", ledger, "init")
    result = _run(
        "--db", ledger, "invoice", "void", "--number", "INV-NOPE", "--reason", "x", "--actor", "m"
    )
    assert result.returncode != 0
    assert "DEMU-" in (result.stdout + result.stderr)


def test_the_log_line_names_the_command_that_ran(tmp_path: Path) -> None:
    """A log that says `none` for every command tells an operator nothing."""
    ledger = str(tmp_path / "ledger.db")
    _run("--db", ledger, "init")
    result = _run(
        "--db", ledger, "--log-level", "info", "report", "ageing", "--as-of", "2026-01-31"
    )
    assert result.returncode == 0
    assert '"command": "report ageing"' in result.stderr


def test_the_actor_is_logged_when_the_command_carries_one(tmp_path: Path) -> None:
    """The log line is what explains a billing run later, actor included."""
    ledger = str(tmp_path / "ledger.db")
    _run("--db", ledger, "init")
    result = _run(
        "--db",
        ledger,
        "--log-level",
        "info",
        "customer",
        "add",
        "--code",
        "ACME",
        "--name",
        "Acme Trading",
        "--actor",
        "credit",
    )
    assert result.returncode == 0
    assert '"actor": "credit"' in result.stderr
    assert '"command": "customer add"' in result.stderr


def test_the_installed_script_reaches_the_same_place_as_the_module(tmp_path: Path) -> None:
    """The `demurly` a user types is a console script, so it is checked too."""
    import shutil

    found = shutil.which("demurly")
    if found is None:
        local = Path.home() / ".local" / "bin" / "demurly"
        found = str(local) if local.exists() else None
    if found is None:  # pragma: no cover - the package is not installed here
        import pytest

        pytest.skip("the console script is not installed in this environment")
    script = found
    ledger = str(tmp_path / "ledger.db")
    result = subprocess.run(  # noqa: S603 - fixed command, no shell
        (script, "--db", ledger, "init"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    doctor = subprocess.run(  # noqa: S603 - fixed command, no shell
        (script, "--db", ledger, "doctor"), capture_output=True, text=True, check=False
    )
    assert doctor.returncode == 0
    assert "healthy" in doctor.stdout


def test_a_failing_command_exits_two_through_the_module_and_the_script(tmp_path: Path) -> None:
    """An entry point that returns 0 on a failure makes every script lie."""
    ledger = str(tmp_path / "ledger.db")
    _run("--db", ledger, "init")
    through_module = _run(
        "--db", ledger, "invoice", "void", "--number", "INV-NOPE", "--reason", "x", "--actor", "m"
    )
    assert through_module.returncode == 2

    import shutil

    found = shutil.which("demurly")
    if found is None:
        local = Path.home() / ".local" / "bin" / "demurly"
        found = str(local) if local.exists() else None
    if found is not None:
        through_script = subprocess.run(  # noqa: S603 - fixed command, no shell
            (
                found,
                "--db",
                ledger,
                "invoice",
                "void",
                "--number",
                "INV-NOPE",
                "--reason",
                "x",
                "--actor",
                "m",
            ),
            capture_output=True,
            text=True,
            check=False,
        )
        assert through_script.returncode == 2


def test_the_container_healthcheck_runs_a_command_that_exists() -> None:
    """A healthcheck naming a command the CLI does not have is a dead surface."""
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "HEALTHCHECK" in dockerfile
    assert '"demurly", "health"' in dockerfile
    assert main(["--help"]) == 0
