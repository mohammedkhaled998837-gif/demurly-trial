"""Customer segments: the grouping the desk reports its collection on."""

from __future__ import annotations

import pytest

from conftest import World
from demurly.domain.registry import register_customer, update_customer_terms
from demurly.specs.errors import DemurlyError
from demurly.store import customers as customers_store
from demurly.store.db import Database


def test_a_customer_can_be_registered_inside_a_segment(db: Database) -> None:
    """A carrier and a forwarder are not one book, however alike they look."""
    record = register_customer(
        db, actor="setup", code="NVO1", name="Delta Forwarding", segment="nvocc"
    )
    assert record["segment"] == "NVOCC"
    assert customers_store.get_customer(db.connection, "NVO1")["segment"] == "NVOCC"


def test_a_customer_without_a_segment_is_not_forced_into_one(db: Database) -> None:
    """The field is optional, so a desk that does not group yet is not blocked."""
    record = register_customer(db, actor="setup", code="ACME", name="Acme Trading")
    assert record["segment"] == ""


def test_a_segment_can_be_changed_later(db: Database, world: World) -> None:
    """A customer that changes trade changes group, and the change is audited."""
    updated = update_customer_terms(db, actor="setup", code=world.customer, segment="shipper")
    assert updated["segment"] == "SHIPPER"
    rows = db.connection.execute(
        "SELECT action, detail_json FROM audit_log WHERE action = 'customer.updated'"
    ).fetchall()
    assert rows
    assert "segment" in str(rows[-1]["detail_json"])


def test_a_segment_that_is_too_long_is_refused(db: Database) -> None:
    """A label that does not fit a column is a typo, not a grouping."""
    with pytest.raises(DemurlyError):
        register_customer(db, actor="setup", code="LONG1", name="Long Segment", segment="x" * 41)


def test_the_segment_shows_on_the_customer_list(db: Database, world: World, capsys) -> None:
    """Whoever reads the list sees the grouping without asking."""
    from demurly.cli.main import main

    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    capsys.readouterr()
    assert main(["--db", str(db.path), "customer", "list"]) == 0
    out = capsys.readouterr().out
    assert "NVOCC" in out


def test_the_segment_is_set_from_the_parser(db: Database, capsys) -> None:
    """The setup commands take the label, on the way in and on the way through."""
    from demurly.cli.main import main

    assert (
        main(
            [
                "--db",
                str(db.path),
                "customer",
                "add",
                "--code",
                "NVO1",
                "--name",
                "Delta Forwarding",
                "--segment",
                "nvocc",
                "--actor",
                "setup",
            ]
        )
        == 0
    )
    assert "NVOCC" in capsys.readouterr().out
    assert (
        main(
            [
                "--db",
                str(db.path),
                "customer",
                "update",
                "--code",
                "NVO1",
                "--segment",
                "shipper",
                "--actor",
                "setup",
            ]
        )
        == 0
    )
    assert "SHIPPER" in capsys.readouterr().out


def _billed(db: Database, world: World, *, issued_on: str = "2026-05-01") -> dict:
    """One invoice for the seeded customer, so the book has a balance."""
    from conftest import ship
    from demurly.domain.invoices import create_invoice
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
    return create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on=issued_on
    ).invoice


def test_the_dso_can_be_measured_per_segment(db: Database, world: World) -> None:
    """A book that collects in sixty days can still have one bad half."""
    from demurly.domain.dso import dso

    _billed(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    payload = dso(db, as_of="2026-06-30")
    segments = {row["segment"]: row for row in payload["segments"]}
    assert "NVOCC" in segments
    assert segments["NVOCC"]["customers"] == 1
    assert segments["NVOCC"]["dso_days"] == payload["dso_days"]


def test_a_customer_with_no_segment_is_reported_as_unassigned(db: Database, world: World) -> None:
    """The segments have to add up to the book, so nothing is dropped."""
    from demurly.domain.dso import dso

    _billed(db, world)
    segments = {row["segment"]: row for row in dso(db, as_of="2026-06-30")["segments"]}
    assert "unassigned" in segments
    assert segments["unassigned"]["billed"] == "30.00"


def test_the_segments_add_up_to_the_book(db: Database, world: World) -> None:
    """Two segments, one book: the parts must sum to the whole."""
    from demurly.domain.dso import dso

    _billed(db, world)
    register_customer(db, actor="setup", code="NVO1", name="Delta", segment="nvocc")
    update_customer_terms(db, actor="setup", code=world.customer, segment="shipper")
    payload = dso(db, as_of="2026-06-30")
    assert {row["segment"] for row in payload["segments"]} == {"SHIPPER"}
    assert sum(row["customers"] for row in payload["segments"]) == len(payload["customers"])
    assert payload["segments"][0]["billed"] == payload["billed"]


def test_the_segment_view_runs_from_the_parser(db: Database, world: World, capsys) -> None:
    """`report dso --by-segment` answers with the segment column."""
    from demurly.cli.main import main

    _billed(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    capsys.readouterr()
    assert (
        main(["--db", str(db.path), "report", "dso", "--as-of", "2026-06-30", "--by-segment"]) == 0
    )
    out = capsys.readouterr().out
    assert "NVOCC" in out
    assert "segment" in out.splitlines()[0]


def _late_invoice(db: Database, world: World, *, issued_on: str = "2026-01-24") -> dict:
    """One invoice old enough to sit in the late buckets."""
    from conftest import ship
    from demurly.domain.invoices import create_invoice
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
    return create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on=issued_on
    ).invoice


def test_the_ageing_rolls_up_by_segment(db: Database, world: World) -> None:
    """A book can look healthy in total and still carry one trade that never pays."""
    from demurly.domain.receivables import ageing

    _late_invoice(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    payload = ageing(db, as_of="2026-06-30")
    segments = {row["segment"]: row for row in payload["segments"]}
    assert "NVOCC" in segments
    assert segments["NVOCC"]["total"] == "30.00"
    assert segments["NVOCC"]["90+"] == "30.00"
    assert sum(int(row["total_cents"]) for row in payload["segments"]) == sum(
        int(row["total_cents"]) for row in payload["customers"]
    )


def test_a_customer_with_no_segment_still_adds_up(db: Database, world: World) -> None:
    """The rollup must not drop the accounts nobody has grouped yet."""
    from demurly.domain.receivables import ageing

    _late_invoice(db, world)
    payload = ageing(db, as_of="2026-06-30")
    assert [row["segment"] for row in payload["segments"]] == ["unassigned"]
    assert payload["segments"][0]["total"] == "30.00"


def test_the_ageing_csv_can_be_the_rollup(db: Database, world: World, tmp_path) -> None:
    """The credit meeting reads the trade; the accounts belong to the chaser."""
    import csv

    from demurly.domain.csv_export import export_ageing

    _late_invoice(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    path = tmp_path / "segments.csv"
    result = export_ageing(db, path=path, as_of="2026-06-30", by_segment=True)
    assert result["rows"] == 1
    assert result["by_segment"] is True
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["total"] == "30.00"


def test_the_segment_ageing_runs_from_the_parser(
    db: Database, world: World, tmp_path, capsys
) -> None:
    """`report ageing --by-segment` answers with the segment column."""
    from demurly.cli.main import main

    _late_invoice(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    capsys.readouterr()
    assert (
        main(["--db", str(db.path), "report", "ageing", "--as-of", "2026-06-30", "--by-segment"])
        == 0
    )
    out = capsys.readouterr().out
    assert "NVOCC" in out
    assert out.splitlines()[0].startswith("segment")
    capsys.readouterr()
    target = tmp_path / "segments.csv"
    assert (
        main(
            [
                "--db",
                str(db.path),
                "export",
                "ageing",
                "--as-of",
                "2026-06-30",
                "--by-segment",
                "--file",
                str(target),
            ]
        )
        == 0
    )
    assert "rows\t1" in capsys.readouterr().out


def test_the_rollup_is_one_spelling_for_every_report(db: Database, world: World) -> None:
    """Ageing and DSO must not disagree about which segment an account is in."""
    from demurly.domain.dso import dso
    from demurly.domain.receivables import ageing
    from demurly.domain.segments import UNASSIGNED, segment_map

    _late_invoice(db, world)
    assert segment_map(db)[world.customer] == UNASSIGNED
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    assert segment_map(db)[world.customer] == "NVOCC"
    aged = {row["segment"] for row in ageing(db, as_of="2026-06-30")["segments"]}
    measured = {row["segment"] for row in dso(db, as_of="2026-06-30")["segments"]}
    assert aged == measured == {"NVOCC"}


def test_the_rollup_formats_the_money_it_sums(db: Database, world: World) -> None:
    """A rollup that returned raw cents would read as millions on a page."""
    from demurly.domain.segments import roll_up

    rows = [
        {"customer": "A", "billed_cents": 1000},
        {"customer": "B", "billed_cents": 250},
    ]
    rolled = roll_up(rows, segments={"A": "NVOCC", "B": "NVOCC"}, cents_keys=("billed_cents",))
    assert rolled[0]["segment"] == "NVOCC"
    assert rolled[0]["billed_cents"] == 1250
    assert rolled[0]["billed"] == "12.50"


def test_the_collection_rate_can_be_read_per_segment(db: Database, world: World) -> None:
    """A trade that bills well and collects badly is invisible per account."""
    from demurly.domain.collections import collections

    _billed(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    payload = collections(db, as_of="2026-06-30", months=6)
    segments = {row["segment"]: row for row in payload["by_segment"]}
    assert "NVOCC" in segments
    assert segments["NVOCC"]["billed"] == "30.00"
    assert segments["NVOCC"]["collection_pct"] == 0.0


def test_a_customer_with_no_segment_collects_into_unassigned(db: Database, world: World) -> None:
    """The rollup must not drop the accounts nobody has grouped yet."""
    from demurly.domain.collections import collections

    _billed(db, world)
    payload = collections(db, as_of="2026-06-30", months=6)
    assert [row["segment"] for row in payload["by_segment"]] == ["unassigned"]
    assert payload["by_segment"][0]["billed"] == "30.00"


def test_the_worst_collecting_segment_comes_first(db: Database, world: World) -> None:
    """The page is read from the top, so the trade that pays least is there."""
    from demurly.domain.collections import collections
    from demurly.domain.payments import record_payment
    from demurly.specs.enums import PaymentMethod

    _billed(db, world)
    register_customer(db, actor="setup", code="NVO1", name="Delta", segment="nvocc")
    update_customer_terms(db, actor="setup", code=world.customer, segment="shipper")
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-05-20",
        amount="30.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-1",
    )
    rows = collections(db, as_of="2026-06-30", months=6)["by_segment"]
    assert [row["segment"] for row in rows if row["collection_pct"] is not None] == ["SHIPPER"]


def test_the_segment_collection_view_runs_from_the_parser(
    db: Database, world: World, capsys
) -> None:
    """`report collections --by-segment` answers with the segment column."""
    from demurly.cli.main import main

    _billed(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db.path),
                "report",
                "collections",
                "--as-of",
                "2026-06-30",
                "--by-segment",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "NVOCC" in out
    assert out.splitlines()[0].startswith("segment")


def test_the_money_given_up_rolls_up_by_segment(db: Database, world: World) -> None:
    """A trade whose balances get written off is a trade to price differently."""
    from demurly.domain.credit_reporting import write_offs
    from demurly.domain.invoice_adjustments import write_off_invoice

    invoice = _billed(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        amount="30.00",
        reason="carrier accepted the claim",
        written_on="2026-05-20",
    )
    rows = write_offs(db)["by_segment"]
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["amount"] == "30.00"


def test_the_money_held_on_account_rolls_up_by_segment(db: Database, world: World) -> None:
    """A trade that overpays is a trade whose cash nobody applied."""
    from demurly.domain.credit_reporting import unapplied_credits
    from demurly.domain.payments import record_payment
    from demurly.specs.enums import PaymentMethod

    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-05-20",
        amount="25.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-1",
        allow_credit=True,
    )
    rows = unapplied_credits(db, as_of="2026-06-30")["by_segment"]
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["remaining"] == "25.00"


def test_the_segment_views_run_from_the_parser(db: Database, world: World, capsys) -> None:
    """Both flags answer through the real parser."""
    from demurly.cli.main import main
    from demurly.domain.invoice_adjustments import write_off_invoice

    invoice = _billed(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        amount="30.00",
        reason="carrier accepted the claim",
        written_on="2026-05-20",
    )
    capsys.readouterr()
    assert main(["--db", str(db.path), "report", "write-offs", "--by-segment"]) == 0
    assert "NVOCC" in capsys.readouterr().out
    assert (
        main(["--db", str(db.path), "report", "credits", "--as-of", "2026-06-30", "--by-segment"])
        == 0
    )
    credits_out = capsys.readouterr().out
    assert "by_segment" in credits_out or "segment" in credits_out


def test_the_invoiced_money_rolls_up_by_segment(db: Database, world: World) -> None:
    """A trade's share of the month is a question the revenue report can answer."""
    from demurly.domain.reporting import revenue

    _billed(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    rows = revenue(db)["by_segment"]
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["total"] == "30.00"


def test_the_unbilled_money_rolls_up_by_segment(db: Database, world: World) -> None:
    """Work done and not yet invoiced is cash the desk has earned and not asked for."""
    from conftest import ship
    from demurly.domain.period_admin import compute_period
    from demurly.domain.receivables import unbilled
    from demurly.specs.enums import ChargeKind

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    rows = unbilled(db)["by_segment"]
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["unbilled"] == "30.00"


def test_both_segment_views_run_from_the_parser(db: Database, world: World, capsys) -> None:
    """Both flags answer through the real parser."""
    from demurly.cli.main import main

    _billed(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    capsys.readouterr()
    assert main(["--db", str(db.path), "report", "revenue", "--by-segment"]) == 0
    assert "NVOCC" in capsys.readouterr().out
    assert main(["--db", str(db.path), "report", "unbilled", "--by-segment"]) == 0
    assert "NVOCC" in capsys.readouterr().out


def test_the_claimable_money_rolls_up_by_segment(db: Database, world: World) -> None:
    """A claim window is a deadline, and a trade can be the one missing it."""
    from conftest import ship
    from demurly.domain.period_admin import compute_period
    from demurly.domain.receivables import time_bar
    from demurly.specs.enums import ChargeKind

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    rows = time_bar(db, as_of="2026-02-01")["by_segment"]
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["amount"] == "30.00"


def test_the_time_bar_segment_view_runs_from_the_parser(db: Database, world: World, capsys) -> None:
    """`report time-bar --by-segment` prints the segment column."""
    from conftest import ship
    from demurly.cli.main import main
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
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    capsys.readouterr()
    assert (
        main(["--db", str(db.path), "report", "time-bar", "--as-of", "2026-02-01", "--by-segment"])
        == 0
    )
    out = capsys.readouterr().out
    assert "NVOCC" in out
    assert out.splitlines()[0].startswith("segment")
