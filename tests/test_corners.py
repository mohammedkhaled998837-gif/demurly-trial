"""The last corners: option-less invocations, refusals and helper edge cases."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from demurly.cli.main import main
from demurly.cli.render import emit, money_row
from demurly.domain.calendar import working_days_between
from demurly.domain.containers import check_digit, is_valid
from demurly.specs.errors import DemurlyError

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
        "--actor",
        "setup",
    ),
    (
        "location",
        "add",
        "--code",
        "DEPOT",
        "--name",
        "Depot",
        "--kind",
        "depot",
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
        "V",
        "--voyage",
        "1",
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
        '[{"from_day":1,"to_day":5,"per_day_cents":1500},{"from_day":6,"per_day_cents":3000}]',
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
        "DEPOT",
        "--on",
        "2026-01-20",
        "--actor",
        "gate",
    ),
]


def seed(db: Path) -> None:
    for step in SEED_STEPS:
        assert main(["--db", str(db), *step]) == 0, step


def test_init_without_a_db_path_is_refused() -> None:
    assert main(["init"]) == 2


def test_customer_update_and_free_days_through_the_cli(tmp_path: Path) -> None:
    db = tmp_path / "cli.db"
    seed(db)
    assert (
        main(
            [
                "--db",
                str(db),
                "customer",
                "update",
                "--code",
                "ACME",
                "--terms",
                "45",
                "--discount-bp",
                "500",
                "--inactive",
                "--actor",
                "credit",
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
                "free-days",
                "--code",
                "BKG-1",
                "--kind",
                "demurrage",
                "--days",
                "3",
                "--reason",
                "negotiated",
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


def test_invoice_preview_overdue_and_payment_list_through_the_cli(tmp_path: Path) -> None:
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
            ["--db", str(db), "invoice", "preview", "--customer", "ACME", "--issued", "2026-01-24"]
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
    assert main(["--db", str(db), "report", "overdue", "--as-of", "2026-03-01"]) == 1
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
                "5.00",
                "--method",
                "cash",
                "--reference",
                "R-1",
                "--invoice",
                "INV-2026-00001",
                "--actor",
                "cashier",
            ]
        )
        == 0
    )
    assert main(["--db", str(db), "payment", "list", "--customer", "ACME"]) == 0


def test_export_periods_through_the_cli(tmp_path: Path) -> None:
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
    target = tmp_path / "periods.csv"
    assert (
        main(["--db", str(db), "export", "periods", "--file", str(target), "--customer", "ACME"])
        == 0
    )
    assert target.exists()


def test_a_bad_date_is_reported_as_unusable(tmp_path: Path) -> None:
    db = tmp_path / "cli.db"
    seed(db)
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
                "31/01/2026",
                "--actor",
                "desk",
            ]
        )
        == 2
    )


def test_working_days_refuse_a_backwards_clock() -> None:
    with pytest.raises(ValueError, match="cannot end before it starts"):
        working_days_between(date(2026, 2, 1), date(2026, 1, 1), frozenset())


def test_container_check_digit_rejects_foreign_characters() -> None:
    with pytest.raises(DemurlyError):
        check_digit("CSQU30543€")
    assert is_valid("CSQU3054383") is True


def test_money_row_and_plain_emit(capsys: pytest.CaptureFixture[str]) -> None:
    rendered = money_row({"amount_cents": 150, "note": "x"}, "amount_cents")
    assert rendered["amount_cents"] == "1.50"
    emit(["one", "two"], as_json=False)
    assert capsys.readouterr().out.split() == ["one", "two"]
