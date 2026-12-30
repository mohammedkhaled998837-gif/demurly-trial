"""The month-end pack against the month before it."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain import reporting
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _bill(db: Database, world: World, issued_on: str) -> None:
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on=issued_on)


def test_the_previous_month_wraps_across_a_year() -> None:
    assert reporting.previous_month("2026-01") == "2025-12"
    assert reporting.previous_month("2026-03") == "2026-02"


def test_the_pack_without_compare_carries_no_change(db: Database, world: World) -> None:
    payload = reporting.monthly_pack(db, month="2026-01")
    assert "change" not in payload
    assert "previous_month" not in payload


def test_the_compare_pack_reports_the_change_in_invoiced_money(db: Database, world: World) -> None:
    ship(db, world)
    _bill(db, world, issued_on="2026-01-24")
    payload = reporting.monthly_pack(db, month="2026-01", compare=True)
    assert payload["previous_month"] == "2025-12"
    assert payload["change"]["invoiced_cents"] == 3000
    assert payload["change"]["invoices"] == 1


def test_a_quiet_month_shows_no_change(db: Database, world: World) -> None:
    payload = reporting.monthly_pack(db, month="2026-05", compare=True)
    assert payload["change"]["invoiced_cents"] == 0
    assert payload["change"]["billable_days"] == 0
    assert payload["change"]["disputes"] == 0


def test_the_pack_counts_the_money_open_disputes_are_holding(db: Database, world: World) -> None:
    """A frozen period is neither invoiced nor overdue, so the pack says it outright."""
    from demurly.domain.disputes import open_dispute

    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    open_dispute(
        db,
        actor="desk",
        period_id=int(period["id"]),
        opened_on="2026-01-21",
        reason="the free days were counted from the wrong move",
    )
    payload = reporting.monthly_pack(db, month="2026-01")
    assert payload["held"]["disputes"] == 1
    assert payload["held"]["customers"] == 1
    assert payload["held"]["amount"] == "30.00"


def test_the_compare_pack_reports_the_change_in_held_money(db: Database, world: World) -> None:
    """A month that started holding money should say so against the one before."""
    from demurly.domain.disputes import open_dispute

    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    open_dispute(
        db,
        actor="desk",
        period_id=int(period["id"]),
        opened_on="2026-01-21",
        reason="the free days were counted from the wrong move",
    )
    payload = reporting.monthly_pack(db, month="2026-01", compare=True)
    assert payload["change"]["held_cents"] == 3000
    assert reporting.monthly_pack(db, month="2026-02")["held"]["disputes"] == 1


def test_the_pack_carries_the_collection_figures(db: Database, world: World) -> None:
    """The pack is what a desk argues over, so it has to carry the whole picture."""
    ship(db, world)
    _bill(db, world, issued_on="2026-01-24")
    payload = reporting.monthly_pack(db, month="2026-01")
    assert payload["dso"]["outstanding"] == "30.00"
    assert payload["dso"]["dso_days"] is not None
    assert payload["provision"]["provision"] == "0.30"
    assert payload["provision"]["balance"] == "30.00"
    assert payload["promises"]["standing"] == 0


def test_the_compare_pack_reports_the_move_in_the_dso(db: Database, world: World) -> None:
    """A month where the book slowed down is the month to look at."""
    ship(db, world)
    _bill(db, world, issued_on="2026-01-24")
    payload = reporting.monthly_pack(db, month="2026-02", compare=True)
    assert payload["previous_month"] == "2026-01"
    assert "dso_days" in payload["change"]
    assert "provision_cents" in payload["change"]
    assert payload["change"]["provision_cents"] >= 0


def test_the_pack_can_be_written_as_a_flat_csv(db: Database, world: World, tmp_path) -> None:
    """An accountant pastes the pack into a model, so it leaves as a file."""
    import csv

    from demurly.domain.csv_export_accounting import export_pack

    ship(db, world)
    _bill(db, world, issued_on="2026-01-24")
    path = tmp_path / "pack.csv"
    result = export_pack(db, path=path, month="2026-01", compare=True)
    assert result["rows"] > 15
    assert result["invoiced"] == "30.00"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    lines = {(row["section"], row["line"]): row["value"] for row in rows}
    assert lines[("month", "month")] == "2026-01"
    assert lines[("invoices", "total")] == "30.00"
    assert ("compare", "previous_month") in lines


def test_the_pack_export_runs_from_the_parser(tmp_path, capsys) -> None:
    """The export command answers through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    out = tmp_path / "pack.csv"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "export", "pack", "--month", "2026-01", "--file", str(out)]) == 0
    assert out.exists()
    out_text = capsys.readouterr().out
    assert "rows\t23" in out_text


def test_the_pack_carries_the_credit_position(db: Database, world: World) -> None:
    """A month that closes with accounts stopped is a month that goes bad later."""
    from demurly.domain.credit_holds import place_credit_hold
    from demurly.domain.monthly_pack import monthly_pack

    ship(db, world)
    _bill(db, world, issued_on="2026-01-24")
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-01-20",
    )
    pack = monthly_pack(db, month="2026-01")
    assert pack["credit"]["holds"] == 1
    assert pack["credit"]["accounts"] == 1
    assert pack["credit"]["stopped"] == world.customer
    assert pack["credit"]["late"] == "0.00"


def test_the_credit_lines_reach_the_flat_csv(db: Database, world: World, tmp_path) -> None:
    """The accountant's file carries the same three figures as the pack."""
    import csv

    from demurly.domain.credit_holds import place_credit_hold
    from demurly.domain.csv_export_accounting import export_pack

    ship(db, world)
    _bill(db, world, issued_on="2026-01-24")
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-01-20",
    )
    path = tmp_path / "pack.csv"
    result = export_pack(db, path=path, month="2026-01")
    assert result["credit_holds"] == 1
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    lines = {(row["section"], row["line"]): row["value"] for row in rows}
    assert lines[("credit", "holds")] == "1"
    assert lines[("credit", "stopped")] == world.customer
    assert lines[("credit", "watches")] == "0"


def test_the_pack_carries_the_segments(db: Database, world: World) -> None:
    """A pack that only totals the book hides the trade that is slowing down."""
    from demurly.domain.monthly_pack import monthly_pack
    from demurly.domain.registry import update_customer_terms

    ship(db, world)
    _bill(db, world, issued_on="2026-01-24")
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    pack = monthly_pack(db, month="2026-01")
    assert pack["segments"]
    assert pack["segments"][0]["segment"] == "NVOCC"
    assert pack["segments"][0]["outstanding"] == "30.00"


def test_the_segments_reach_the_flat_csv(db: Database, world: World, tmp_path) -> None:
    """The accountant's file carries the same lines as the pack."""
    import csv

    from demurly.domain.csv_export_accounting import export_pack
    from demurly.domain.registry import update_customer_terms

    ship(db, world)
    _bill(db, world, issued_on="2026-01-24")
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    path = tmp_path / "pack.csv"
    result = export_pack(db, path=path, month="2026-01")
    assert result["segments"] == 1
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    lines = {(row["section"], row["line"]): row["value"] for row in rows}
    assert lines[("segments", "NVOCC accounts")] == "1"
    assert lines[("segments", "NVOCC outstanding")] == "30.00"


def test_the_pack_counts_what_the_month_has_earned_and_not_billed(
    db: Database, world: World
) -> None:
    """A pack that counts only invoices hides the money the next month starts with."""
    from conftest import ship
    from demurly.domain.monthly_pack import monthly_pack

    ship(db, world, empty_return=None)
    pack = monthly_pack(db, month="2026-01")
    assert pack["accrual"]["clocks"] == 1
    assert pack["accrual"]["accrued"] != "0.00"
    # The terminal clock closed at the gate-out; the depot one is still running.
    assert pack["accrual"]["detention"] == pack["accrual"]["accrued"]
    assert pack["accrual"]["demurrage"] == "0.00"


def test_the_pack_carries_the_plans_and_the_drawer(db: Database, world: World) -> None:
    """The two registers are part of how the month ended, not a separate errand."""
    from conftest import ship
    from demurly.domain.cheques import register_cheque
    from demurly.domain.instalments import create_plan
    from demurly.domain.invoices import create_invoice
    from demurly.domain.monthly_pack import monthly_pack
    from demurly.domain.period_admin import compute_period
    from demurly.specs.enums import ChargeKind

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    invoice = create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice
    create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-20",
        due_on="2026-02-20",
        amount="10.00",
        reference="CHQ-7001",
    )
    pack = monthly_pack(db, month="2026-01")
    assert pack["plans"]["plans"] == 1
    assert pack["plans"]["scheduled"] == "30.00"
    assert pack["cheques"]["held"] == "10.00"
    assert pack["cheques"]["held_count"] == 1
