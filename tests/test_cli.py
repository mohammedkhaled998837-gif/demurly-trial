"""End-to-end behaviour through the real entry point: text, JSON and exit codes."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from conftest import World
from demurly.cli.main import main


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    """Run the CLI in-process and capture both streams."""
    code = main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _run_steps(capsys: pytest.CaptureFixture[str], db_path: Path, steps: list) -> None:
    """Drive each step through the real entry point and stop on the first refusal."""
    for step in steps:
        code, _, err = run(capsys, "--db", str(db_path), *step)
        assert code == 0, (step, err)


def _seed_registry(capsys: pytest.CaptureFixture[str], db_path: Path, world: World) -> None:
    """Locations, the customer and the equipment type a booking needs."""
    steps = [
        ("init",),
        (
            "location",
            "add",
            "--code",
            world.port,
            "--name",
            "Alexandria",
            "--kind",
            "port",
            "--actor",
            "setup",
        ),
        (
            "location",
            "add",
            "--code",
            world.depot,
            "--name",
            "Depot",
            "--kind",
            "depot",
            "--actor",
            "setup",
        ),
        ("carrier", "add", "--code", world.carrier, "--name", "Maersk Line", "--actor", "setup"),
    ]
    _run_steps(capsys, db_path, steps)


def _seed_booking(capsys: pytest.CaptureFixture[str], db_path: Path, world: World) -> None:
    """The booking, then the tariffs that price it."""
    steps = [
        (
            "customer",
            "add",
            "--code",
            world.customer,
            "--name",
            "Acme Trading",
            "--terms",
            "30",
            "--actor",
            "setup",
        ),
        (
            "type",
            "add",
            "--code",
            world.type_code,
            "--name",
            "40ft high cube",
            "--teu",
            "2",
            "--actor",
            "setup",
        ),
        (
            "container",
            "add",
            "--number",
            world.container,
            "--type",
            world.type_code,
            "--carrier",
            world.carrier,
            "--actor",
            "setup",
        ),
        (
            "booking",
            "open",
            "--code",
            world.booking,
            "--customer",
            world.customer,
            "--carrier",
            world.carrier,
            "--bl",
            "BL-1",
            "--vessel",
            "Maersk Sealand",
            "--voyage",
            "012W",
            "--opened",
            "2026-01-01",
            "--actor",
            "setup",
        ),
    ]
    _run_steps(capsys, db_path, steps)
    _seed_tariffs(capsys, db_path, world)


def _seed_tariffs(capsys: pytest.CaptureFixture[str], db_path: Path, world: World) -> None:
    """Both tariffs the booking is priced by."""
    steps = [
        (
            "tariff",
            "add",
            "--carrier",
            world.carrier,
            "--type",
            world.type_code,
            "--kind",
            "demurrage",
            "--free-days",
            "5",
            "--basis",
            "calendar",
            "--tiers",
            '[{"from_day":1,"to_day":5,"per_day_cents":1500},'
            '{"from_day":6,"to_day":10,"per_day_cents":3000},'
            '{"from_day":11,"per_day_cents":4500}]',
            "--actor",
            "setup",
        ),
    ]
    _run_steps(capsys, db_path, steps)


def _seed_setup(capsys: pytest.CaptureFixture[str], db_path: Path, world: World) -> None:
    """The desk itself: registry first, then the booking and its tariffs."""
    _seed_registry(capsys, db_path, world)
    _seed_booking(capsys, db_path, world)


def _seed_cycle(capsys: pytest.CaptureFixture[str], db_path: Path, world: World) -> None:
    """One container through its cycle, so the read commands have something to read."""
    steps = [
        (
            "move",
            "record",
            "--container",
            world.container,
            "--booking",
            world.booking,
            "--kind",
            "discharge",
            "--location",
            world.port,
            "--on",
            "2026-01-05",
            "--actor",
            "gate",
        ),
        (
            "move",
            "record",
            "--container",
            world.container,
            "--booking",
            world.booking,
            "--kind",
            "gate_out",
            "--location",
            world.port,
            "--on",
            "2026-01-12",
            "--actor",
            "gate",
        ),
    ]
    _run_steps(capsys, db_path, steps)


def seed(capsys: pytest.CaptureFixture[str], db_path: Path, world: World) -> None:
    """Build the ordinary desk through the CLI itself."""
    _seed_setup(capsys, db_path, world)
    _seed_cycle(capsys, db_path, world)


def test_full_cycle_through_the_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], world: World
) -> None:
    db_path = tmp_path / "cli.db"
    seed(capsys, db_path, world)
    code, out, _ = run(
        capsys,
        "--db",
        str(db_path),
        "clock",
        "compute",
        "--container",
        world.container,
        "--booking",
        world.booking,
        "--kind",
        "demurrage",
        "--actor",
        "desk",
    )
    assert code == 0
    assert "30.00" in out
    code, out, _ = run(
        capsys,
        "--db",
        str(db_path),
        "invoice",
        "create",
        "--customer",
        world.customer,
        "--issued",
        "2026-01-24",
        "--actor",
        "billing",
    )
    assert code == 0
    assert "INV-2026-00001" in out
    code, out, _ = run(capsys, "--db", str(db_path), "doctor")
    assert code == 0
    assert "healthy" in out


def test_json_output_is_machine_readable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], world: World
) -> None:
    db_path = tmp_path / "cli.db"
    seed(capsys, db_path, world)
    code, out, _ = run(capsys, "--json", "--db", str(db_path), "container", "list")
    assert code == 0
    payload = json.loads(out)
    assert payload[0]["number"] == world.container


def test_a_bad_container_number_exits_two_with_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], world: World
) -> None:
    db_path = tmp_path / "cli.db"
    seed(capsys, db_path, world)
    code, _, err = run(
        capsys,
        "--json",
        "--db",
        str(db_path),
        "container",
        "add",
        "--number",
        "CSQU3054384",
        "--type",
        world.type_code,
        "--carrier",
        world.carrier,
        "--actor",
        "setup",
    )
    assert code == 2
    payload = json.loads(err)
    assert payload["error"]["code"] == "DEMU-1017"


def test_a_domain_refusal_exits_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], world: World
) -> None:
    db_path = tmp_path / "cli.db"
    seed(capsys, db_path, world)
    code, _, err = run(
        capsys,
        "--db",
        str(db_path),
        "clock",
        "compute",
        "--container",
        world.container,
        "--booking",
        world.booking,
        "--kind",
        "detention",
        "--actor",
        "desk",
    )
    assert code == 1
    assert "DEMU-2005" in err or "DEMU-2003" in err


def test_missing_database_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = run(capsys, "--db", str(tmp_path / "absent.db"), "container", "list")
    assert code == 2
    assert "DEMU-1012" in err


def test_no_db_option_is_a_usage_refusal(capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = run(capsys, "container", "list")
    assert code == 2
    assert "DEMU-1012" in err


def test_doctor_codes_lists_the_catalogue(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db_path = tmp_path / "cli.db"
    run(capsys, "--db", str(db_path), "init")
    code, out, _ = run(capsys, "--json", "--db", str(db_path), "doctor", "--codes")
    assert code == 0
    payload = json.loads(out)
    codes = {item["code"] for item in payload}
    assert "DEMU-1001" in codes
    assert "DEMU-2014" in codes


def test_import_moves_reports_partial_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], world: World
) -> None:
    db_path = tmp_path / "cli.db"
    seed(capsys, db_path, world)
    csv_path = tmp_path / "moves.csv"
    csv_path.write_text(
        "container,booking,kind,location,occurred_on,note\n"
        f"{world.container},{world.booking},empty_return,{world.depot},2026-02-01,\n"
        "CSQU3054384,BKG-1,gate_out,EGALY,2026-02-05,\n",
        encoding="utf-8",
    )
    code, out, _ = run(
        capsys, "--db", str(db_path), "import", "moves", "--file", str(csv_path), "--actor", "desk"
    )
    assert code == 1
    assert "accepted\t1" in out
    assert "rejected\t1" in out


def test_backup_and_restore_round_trip(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], world: World
) -> None:
    db_path = tmp_path / "cli.db"
    seed(capsys, db_path, world)
    archive = tmp_path / "backup.zip"
    code, out, _ = run(capsys, "--db", str(db_path), "backup", "create", "--file", str(archive))
    assert code == 0
    assert archive.exists()
    restored = tmp_path / "restored.db"
    code, _, err = run(capsys, "restore", "--file", str(archive), "--db", str(restored))
    assert code == 0, err
    code, out, _ = run(capsys, "--json", "--db", str(restored), "container", "list")
    assert code == 0
    assert json.loads(out)[0]["number"] == world.container


def test_log_level_emits_one_json_line_on_stderr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], world: World
) -> None:
    db_path = tmp_path / "cli.db"
    run(capsys, "--db", str(db_path), "init")
    code = main(["--db", str(db_path), "--log-level", "info", "container", "list"])
    captured = capsys.readouterr()
    assert code == 0
    lines = [line for line in captured.err.splitlines() if line.startswith("{")]
    assert lines, captured.err
    payload = json.loads(lines[-1])
    assert payload["command"] == "container list"
    assert payload["status"] == "ok"
    assert payload["duration_ms"] >= 0


def test_a_refusal_is_logged_with_its_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], world: World
) -> None:
    db_path = tmp_path / "cli.db"
    run(capsys, "--db", str(db_path), "init")
    code = main(
        [
            "--db",
            str(db_path),
            "--log-level",
            "info",
            "container",
            "add",
            "--number",
            "BAD",
            "--type",
            "40HC",
            "--carrier",
            "MAEU",
            "--actor",
            "setup",
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    payload = json.loads([line for line in captured.err.splitlines() if line.startswith("{")][-1])
    assert payload["status"] == "refused"
    assert payload["error"] == "DEMU-1017"
    assert payload["actor"] == "setup"


def test_holiday_import_cli_reports_the_rows_it_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], world: World
) -> None:
    db_path = tmp_path / "cli.db"
    seed(capsys, db_path, world)
    csv_path = tmp_path / "holidays.csv"
    csv_path.write_text("day,name\n2026-01-07,Coptic Christmas\nbad,Broken\n", encoding="utf-8")
    code, out, _ = run(
        capsys,
        "--db",
        str(db_path),
        "location",
        "holiday",
        "import",
        "--location",
        world.port,
        "--file",
        str(csv_path),
        "--actor",
        "desk",
    )
    assert code == 1
    assert "accepted\t1" in out
    assert "rejected\t1" in out


def test_health_reports_ok_on_a_sound_ledger(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], world: World
) -> None:
    db_path = tmp_path / "cli.db"
    seed(capsys, db_path, world)
    code, out, _ = run(capsys, "--db", str(db_path), "--json", "health")
    assert code == 0
    payload = json.loads(out)
    assert payload["status"] == "ok"
    assert payload["schema_version"] == payload["expected_schema_version"]


def test_health_exits_non_zero_when_the_ledger_is_damaged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], world: World
) -> None:
    db_path = tmp_path / "cli.db"
    seed(capsys, db_path, world)
    connection = sqlite3.connect(db_path)
    connection.execute("UPDATE tariffs SET tiers_json = 'not json'")
    connection.commit()
    connection.close()
    code, out, _ = run(capsys, "--db", str(db_path), "--json", "health")
    assert code == 1
    payload = json.loads(out)
    assert payload["status"] == "degraded"
    assert payload["checks"]["tariff_tiers"] is False
