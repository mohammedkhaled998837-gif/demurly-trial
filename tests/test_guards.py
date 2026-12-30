"""Guard files lose their cases quietly unless something counts them.

`docs/guards.md` names every guard file and the test that protects it; this
module checks the table is real, and keeps a floor under the number of tests so a
release cannot quietly drop a file of them.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
GUARDS = REPO_ROOT / "docs" / "guards.md"
FLOOR = REPO_ROOT / ".test-count"


def _rows() -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for line in GUARDS.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
        if len(cells) != 3 or cells[0] in {"file", "---"} or set(cells[0]) == {"-"}:
            continue
        rows.append((cells[0], cells[2]))
    return rows


def test_every_guard_file_exists_and_names_a_real_test() -> None:
    rows = _rows()
    assert rows, "docs/guards.md lists no guard files"
    missing: list[str] = []
    for path, test in rows:
        if not (REPO_ROOT / path).exists():
            missing.append(f"{path} does not exist")
            continue
        module, _, name = test.partition("::")
        source = (
            (REPO_ROOT / module).read_text(encoding="utf-8")
            if (REPO_ROOT / module).exists()
            else ""
        )
        if f"def {name}(" not in source:
            missing.append(f"{test} is not in {module}")
    assert missing == []


def _collected() -> int:
    result = subprocess.run(
        (sys.executable, "-m", "pytest", "--collect-only", "-q"),
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return sum(
        int(match.group(1))
        for match in re.finditer(r"^tests/.*: (\d+)$", result.stdout, re.MULTILINE)
    )


def test_the_number_of_tests_never_falls_below_the_recorded_floor() -> None:
    """A release that drops tests has to say so and move the floor deliberately."""
    floor = int(FLOOR.read_text(encoding="utf-8").strip())
    assert _collected() >= floor
