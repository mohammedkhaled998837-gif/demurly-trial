"""The book by segment: one page a manager can hold a trade to."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.credit_holds import place_credit_hold
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promises import promise_payment
from demurly.domain.registry import register_customer, update_customer_terms
from demurly.domain.segment_report import segment_report
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _invoice(db: Database, world: World, *, issued_on: str = "2026-01-24") -> dict:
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


def test_an_empty_book_has_no_segments(db: Database) -> None:
    """A ledger with no customers has nothing to group, and says so."""
    payload = segment_report(db, as_of="2026-06-30")
    assert payload["segments"] == []
    assert payload["count"] == 0
    assert payload["outstanding"] == "0.00"


def test_every_customer_counts_toward_a_segment(db: Database, world: World) -> None:
    """The account count is of customers, not of the ones that owe money."""
    register_customer(db, actor="setup", code="NVO1", name="Delta", segment="nvocc")
    register_customer(db, actor="setup", code="NVO2", name="Epsilon", segment="nvocc")
    payload = segment_report(db, as_of="2026-06-30")
    segments = {row["segment"]: row for row in payload["segments"]}
    assert segments["NVOCC"]["accounts"] == 2


def test_the_segment_carries_the_money_it_owes(db: Database, world: World) -> None:
    """Outstanding, the money past sixty days and the DSO on one line."""
    _invoice(db, world, issued_on="2026-05-05")
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    payload = segment_report(db, as_of="2026-08-10", days=120)
    row = payload["segments"][0]
    assert row["segment"] == "NVOCC"
    assert row["outstanding"] == "30.00"
    assert row["late_60"] == "30.00"
    assert row["dso_days"] is not None
    assert payload["outstanding"] == "30.00"


def test_a_stopped_account_shows_on_its_segment(db: Database, world: World) -> None:
    """A manager asking about a trade needs to know how much of it is stopped."""
    _invoice(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    row = segment_report(db, as_of="2026-06-30")["segments"][0]
    assert row["stopped"] == 1


def test_a_promise_shows_on_the_segment_that_made_it(db: Database, world: World) -> None:
    """Promised money is the difference between a plan and a hope."""
    invoice = _invoice(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-07-01",
        amount="30.00",
    )
    row = segment_report(db, as_of="2026-06-30")["segments"][0]
    assert row["promised"] == "30.00"


def test_the_small_segments_can_be_left_off(db: Database, world: World) -> None:
    """A long tail of one-off customers is not a page a manager reads."""
    register_customer(db, actor="setup", code="NVO1", name="Delta", segment="nvocc")
    register_customer(db, actor="setup", code="NVO2", name="Epsilon", segment="nvocc")
    payload = segment_report(db, as_of="2026-06-30", min_accounts=2)
    assert [row["segment"] for row in payload["segments"]] == ["NVOCC"]
    assert segment_report(db, as_of="2026-06-30", min_accounts=3)["segments"] == []


def test_a_window_of_zero_days_is_refused(db: Database) -> None:
    """A DSO window with no days has no figure to report."""
    with pytest.raises(DemurlyError) as refused:
        segment_report(db, as_of="2026-06-30", days=0)
    assert refused.value.code is ErrorCode.INVALID_VALUE
    with pytest.raises(DemurlyError):
        segment_report(db, as_of="2026-06-30", min_accounts=-1)


def test_the_report_runs_from_the_parser(db: Database, world: World, capsys) -> None:
    """`report segments` prints the segment, the money and the DSO."""
    from demurly.cli.main import main

    _invoice(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    capsys.readouterr()
    assert main(["--db", str(db.path), "report", "segments", "--as-of", "2026-06-30"]) == 0
    out = capsys.readouterr().out
    assert "NVOCC" in out
    assert "segments\t1" in out
    assert main(["--db", str(db.path), "report", "segments", "--days", "0"]) == 2


def test_the_segment_page_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """The meeting reads the same page the terminal printed."""
    import csv

    from demurly.domain.csv_export_credit import export_segments

    _invoice(db, world, issued_on="2026-05-05")
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    path = tmp_path / "segments.csv"
    result = export_segments(db, path=path, as_of="2026-08-10", days=120)
    assert result["rows"] == 1
    assert result["outstanding"] == "30.00"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["late_60"] == "30.00"
    assert rows[0]["accounts"] == "1"


def test_the_csv_keeps_the_report_order(db: Database, world: World, tmp_path) -> None:
    """The top of the page is the trade that needs the conversation."""
    import csv

    from demurly.domain.csv_export_credit import export_segments

    _invoice(db, world, issued_on="2026-05-05")
    register_customer(db, actor="setup", code="NVO1", name="Delta", segment="nvocc")
    update_customer_terms(db, actor="setup", code=world.customer, segment="shipper")
    path = tmp_path / "segments.csv"
    export_segments(db, path=path, as_of="2026-08-10", days=120)
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert next(row["segment"] for row in rows) == "SHIPPER"


def test_the_export_runs_from_the_parser(db: Database, world: World, tmp_path, capsys) -> None:
    """`export segments` writes the file and says how many segments it wrote."""
    from demurly.cli.main import main

    _invoice(db, world, issued_on="2026-05-05")
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    target = tmp_path / "segments.csv"
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db.path),
                "export",
                "segments",
                "--as-of",
                "2026-08-10",
                "--file",
                str(target),
            ]
        )
        == 0
    )
    assert "rows\t1" in capsys.readouterr().out
    assert target.exists()


def test_the_segment_page_says_how_many_promises_it_missed(db: Database, world: World) -> None:
    """A trade that promises often and misses often is a trade to talk to."""
    invoice = _invoice(db, world, issued_on="2026-05-05")
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-06-01",
        amount="30.00",
    )
    row = segment_report(db, as_of="2026-08-10", days=120)["segments"][0]
    assert row["promised"] == "30.00"
    assert row["promises_late"] == 1


def test_the_segment_page_carries_the_policy_terms(db: Database, world: World) -> None:
    """The page says what the trade is supposed to trade on, not only what it does."""
    from demurly.domain.segment_policies import set_segment_policy

    _invoice(db, world, issued_on="2026-05-05")
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    set_segment_policy(db, actor="desk", segment="nvocc", payment_terms_days=45)
    row = segment_report(db, as_of="2026-08-10", days=120)["segments"][0]
    assert row["policy_terms"] == 45


def test_a_segment_with_no_policy_says_nothing_rather_than_zero(db: Database, world: World) -> None:
    """A missing policy is not a policy of zero days."""
    _invoice(db, world, issued_on="2026-05-05")
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    row = segment_report(db, as_of="2026-08-10", days=120)["segments"][0]
    assert row["policy_terms"] is None


def test_the_csv_carries_the_promise_columns(db: Database, world: World, tmp_path) -> None:
    """The meeting file says the same things the page does."""
    import csv

    from demurly.domain.csv_export_credit import export_segments
    from demurly.domain.segment_policies import set_segment_policy

    _invoice(db, world, issued_on="2026-05-05")
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    set_segment_policy(db, actor="desk", segment="nvocc", payment_terms_days=45)
    path = tmp_path / "segments.csv"
    export_segments(db, path=path, as_of="2026-08-10", days=120)
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["policy_terms"] == "45"
    assert rows[0]["promises_late"] == "0"
