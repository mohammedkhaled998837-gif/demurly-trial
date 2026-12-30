"""Check the two independent Docker invocations in the image smoke test."""

import shlex
from pathlib import Path

WORKFLOW = Path(__file__).parents[1] / ".github/workflows/ci.yml"


def _runs() -> dict[str, list[str]]:
    commands = [
        shlex.split(line)
        for line in WORKFLOW.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("docker run ") and "demurly:ci --db " in line
    ]
    return {cmd[-1]: cmd for cmd in commands}


def test_init_and_doctor_mount_the_same_named_volume() -> None:
    commands = _runs()
    mounts = []
    for action in ("init", "doctor"):
        command = commands[action]
        assert "-v" in command[: command.index("demurly:ci")]
        mounts.append(command[command.index("-v") + 1])
    assert mounts[0] == mounts[1]
    name, target = mounts[0].split(":")
    assert name
    assert "/" not in name
    assert target == "/data"


def test_doctor_opens_the_database_initialized_by_the_image() -> None:
    commands = _runs()
    for action in ("init", "doctor"):
        assert commands[action][-4:] == ["demurly:ci", "--db", "/data/smoke.db", action]
