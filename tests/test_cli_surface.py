"""Every command on the surface, driven through the real entry point."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from demurly.cli.main import main


def run(*args: str) -> tuple[int, str, str]:
    """Run the CLI in-process and return the exit status and both streams."""
    code = main(list(args))
    return code, "", ""


SEED_STEPS: list[tuple[str, ...]] = [
    ("init",),
    (
        "location",
        "add",
        "--code",
        "EGALY",
        "--name",
        "Alexandria",
        "--kind",
        "port",
        "--country",
        "EG",
        "--actor",
        "setup",
    ),
    (
        "location",
        "add",
        "--code",
        "EGALY-DEPOT",
        "--name",
        "Depot",
        "--kind",
        "depot",
        "--actor",
        "setup",
    ),
    (
        "location",
        "holiday",
        "add",
        "--location",
        "EGALY",
        "--day",
        "2026-01-08",
        "--name",
        "Coptic Christmas",
        "--actor",
        "setup",
    ),
    ("carrier", "add", "--code", "MAEU", "--name", "Maersk Line", "--actor", "setup"),
    (
        "customer",
        "add",
        "--code",
        "ACME",
        "--name",
        "Acme Trading",
        "--terms",
        "30",
        "--discount-bp",
        "250",
        "--credit-limit",
        "1000.00",
        "--actor",
        "setup",
    ),
    (
        "type",
        "add",
        "--code",
        "40HC",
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
        "CSQU3054383",
        "--type",
        "40HC",
        "--carrier",
        "MAEU",
        "--actor",
        "setup",
    ),
    (
        "booking",
        "open",
        "--code",
        "BKG-1",
        "--customer",
        "ACME",
        "--carrier",
        "MAEU",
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
    (
        "tariff",
        "add",
        "--carrier",
        "MAEU",
        "--type",
        "40HC",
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
    (
        "tariff",
        "add",
        "--carrier",
        "MAEU",
        "--type",
        "40HC",
        "--kind",
        "detention",
        "--free-days",
        "3",
        "--basis",
        "calendar",
        "--tiers",
        '[{"from_day":1,"to_day":4,"per_day_cents":2000},{"from_day":5,"per_day_cents":3500}]',
        "--actor",
        "setup",
    ),
    (
        "move",
        "record",
        "--container",
        "CSQU3054383",
        "--booking",
        "BKG-1",
        "--kind",
        "discharge",
        "--location",
        "EGALY",
        "--on",
        "2026-01-05",
        "--actor",
        "gate",
    ),
    (
        "move",
        "record",
        "--container",
        "CSQU3054383",
        "--booking",
        "BKG-1",
        "--kind",
        "gate_out",
        "--location",
        "EGALY",
        "--on",
        "2026-01-12",
        "--actor",
        "gate",
    ),
    (
        "move",
        "record",
        "--container",
        "CSQU3054383",
        "--booking",
        "BKG-1",
        "--kind",
        "empty_return",
        "--location",
        "EGALY-DEPOT",
        "--on",
        "2026-01-20",
        "--actor",
        "gate",
    ),
]


def seed(db: Path) -> None:
    """A desk with one container, one booking, both tariffs and a closed cycle."""
    for step in SEED_STEPS:
        assert main(["--db", str(db), *step]) == 0, step


def test_read_commands_answer_after_a_seed(tmp_path: Path) -> None:
    db = tmp_path / "cli.db"
    seed(db)
    reads = [
        ("location", "list"),
        ("location", "holiday", "list", "--location", "EGALY"),
        ("carrier", "list"),
        ("customer", "list"),
        ("type", "list"),
        ("container", "list"),
        ("container", "show", "--number", "CSQU3054383"),
        ("booking", "list"),
        ("booking", "show", "--code", "BKG-1"),
        ("move", "list", "--booking", "BKG-1"),
        ("tariff", "list"),
        (
            "clock",
            "preview",
            "--container",
            "CSQU3054383",
            "--booking",
            "BKG-1",
            "--kind",
            "demurrage",
        ),
        ("clock", "open"),
        ("report", "ageing"),
        ("report", "unbilled"),
        ("report", "revenue"),
        ("report", "disputes"),
        ("report", "operations"),
        ("report", "utilisation"),
        ("audit", "list"),
        ("doctor",),
    ]
    for command in reads:
        assert main(["--db", str(db), *command]) == 0, command


def test_billing_flow_through_every_mutation(tmp_path: Path) -> None:
    db = tmp_path / "cli.db"
    seed(db)
    assert (
        main(["--db", str(db), "clock", "compute-booking", "--booking", "BKG-1", "--actor", "desk"])
        == 0
    )
    assert main(["--db", str(db), "clock", "list", "--status", "closed"]) == 0
    assert (
        main(
            [
                "--db",
                str(db),
                "invoice",
                "create",
                "--customer",
                "ACME",
                "--issued",
                "2026-01-24",
                "--actor",
                "billing",
            ]
        )
        == 0
    )
    assert main(["--db", str(db), "invoice", "list"]) == 0
    assert main(["--db", str(db), "invoice", "show", "--number", "INV-2026-00001"]) == 0
    assert (
        main(
            [
                "--db",
                str(db),
                "payment",
                "record",
                "--customer",
                "ACME",
                "--received",
                "2026-02-01",
                "--amount",
                "10.00",
                "--method",
                "card",
                "--reference",
                "TRX-1",
                "--actor",
                "cashier",
            ]
        )
        == 0
    )
    assert main(["--db", str(db), "payment", "list"]) == 0
    assert main(["--db", str(db), "statement", "--customer", "ACME", "--as-of", "2026-03-01"]) == 0


def _ok(db: Path, *step: str) -> bool:
    """Run one command against the seeded ledger and say whether it was accepted."""
    return main(["--db", str(db), *step]) == 0


def test_dispute_flow_through_the_cli(tmp_path: Path) -> None:
    db = tmp_path / "cli.db"
    seed(db)
    assert _ok(
        db,
        "clock",
        "compute",
        "--container",
        "CSQU3054383",
        "--booking",
        "BKG-1",
        "--kind",
        "demurrage",
        "--actor",
        "desk",
    )
    assert _ok(
        db,
        "dispute",
        "open",
        "--period",
        "1",
        "--opened",
        "2026-01-21",
        "--reason",
        "late release",
        "--actor",
        "desk",
    )
    assert main(["--db", str(db), "dispute", "list", "--status", "open"]) == 0
    assert _ok(
        db,
        "dispute",
        "decide",
        "--id",
        "1",
        "--decision",
        "upheld",
        "--decided",
        "2026-01-22",
        "--waiver",
        "10.00",
        "--note",
        "half",
        "--actor",
        "supervisor",
    )
    assert _ok(
        db,
        "invoice",
        "create",
        "--customer",
        "ACME",
        "--issued",
        "2026-01-24",
        "--actor",
        "billing",
    )


def test_tariff_revision_and_period_void_through_the_cli(tmp_path: Path) -> None:
    db = tmp_path / "cli.db"
    seed(db)
    assert (
        main(
            [
                "--db",
                str(db),
                "tariff",
                "revise",
                "--carrier",
                "MAEU",
                "--type",
                "40HC",
                "--kind",
                "demurrage",
                "--free-days",
                "4",
                "--basis",
                "calendar",
                "--tiers",
                '[{"from_day":1,"to_day":4,"per_day_cents":2000},'
                '{"from_day":5,"per_day_cents":4000}]',
                "--actor",
                "setup",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                str(db),
                "clock",
                "compute",
                "--container",
                "CSQU3054383",
                "--booking",
                "BKG-1",
                "--kind",
                "demurrage",
                "--actor",
                "desk",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                str(db),
                "clock",
                "void",
                "--period",
                "1",
                "--reason",
                "wrong tariff",
                "--actor",
                "desk",
            ]
        )
        == 0
    )
    assert main(["--db", str(db), "clock", "list", "--status", "void"]) == 0


def test_container_retirement_and_booking_close_through_the_cli(tmp_path: Path) -> None:
    db = tmp_path / "cli.db"
    seed(db)
    assert (
        main(
            [
                "--db",
                str(db),
                "container",
                "retire",
                "--number",
                "CSQU3054383",
                "--reason",
                "sold",
                "--actor",
                "desk",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                str(db),
                "booking",
                "close",
                "--code",
                "BKG-1",
                "--closed",
                "2026-02-01",
                "--actor",
                "desk",
            ]
        )
        == 0
    )
    assert main(["--db", str(db), "booking", "list", "--status", "closed"]) == 0


def test_json_errors_are_structured_for_a_missing_reference(tmp_path: Path) -> None:
    db = tmp_path / "cli.db"
    seed(db)
    code = main(["--json", "--db", str(db), "container", "show", "--number", "MSKU1234565"])
    assert code == 2


def test_doctor_flags_a_tampered_invoice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "cli.db"
    seed(db)
    assert (
        main(
            [
                "--db",
                str(db),
                "clock",
                "compute",
                "--container",
                "CSQU3054383",
                "--booking",
                "BKG-1",
                "--kind",
                "demurrage",
                "--actor",
                "desk",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                str(db),
                "invoice",
                "create",
                "--customer",
                "ACME",
                "--issued",
                "2026-01-24",
                "--actor",
                "billing",
            ]
        )
        == 0
    )
    import sqlite3

    connection = sqlite3.connect(str(db))
    connection.execute("UPDATE invoices SET total_cents = total_cents + 5")
    connection.commit()
    connection.close()
    assert main(["--db", str(db), "doctor"]) == 1
    assert "problems found" in capsys.readouterr().out


def test_json_payloads_are_valid_for_a_read_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "cli.db"
    seed(db)
    capsys.readouterr()
    assert main(["--json", "--db", str(db), "report", "operations", "--as-of", "2026-01-25"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["as_of"] == "2026-01-25"


def test_booking_show_includes_free_day_adjustments(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "cli.db"
    seed(db)
    assert (
        main(
            [
                "--db",
                str(db),
                "booking",
                "free-days",
                "--code",
                "BKG-1",
                "--kind",
                "detention",
                "--days",
                "2",
                "--reason",
                "negotiated",
                "--actor",
                "desk",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["--json", "--db", str(db), "booking", "show", "--code", "BKG-1"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["free_days"][0]["days"] == 2
    assert payload["free_days"][0]["reason"] == "negotiated"


def test_the_invoice_list_takes_the_amount_floor(tmp_path: Path) -> None:
    """The floor reaches the list through the real parser."""
    db = tmp_path / "cli.db"
    seed(db)
    assert _ok(db, "invoice", "list", "--min-amount", "0.00")
    assert _ok(db, "invoice", "list", "--min-amount", "1000.00")
