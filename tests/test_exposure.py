"""Credit exposure: what a customer owes against the limit they were given."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain import credit_reporting
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import register_customer, update_customer_terms
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _bill(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")


def test_exposure_shows_headroom_against_the_limit(db: Database, world: World) -> None:
    _bill(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, credit_limit_cents=10000)
    payload = credit_reporting.exposure(db)
    row = next(item for item in payload["customers"] if item["customer"] == world.customer)
    assert row["outstanding"] == "30.00"
    assert row["credit_limit"] == "100.00"
    assert row["headroom"] == "70.00"
    assert row["over_limit"] is False


def test_a_customer_with_no_limit_reads_as_unlimited(db: Database, world: World) -> None:
    register_customer(db, actor="setup", code="NOLIMIT", name="No Limit Trading")
    payload = credit_reporting.exposure(db)
    row = next(item for item in payload["customers"] if item["customer"] == "NOLIMIT")
    assert row["credit_limit"] == "unlimited"
    assert row["headroom"] == "unlimited"
    assert row["over_limit"] is False


def test_a_customer_past_their_limit_is_flagged(db: Database, world: World) -> None:
    _bill(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, credit_limit_cents=2000)
    payload = credit_reporting.exposure(db)
    assert payload["over_limit"] == [world.customer]
    row = next(item for item in payload["customers"] if item["customer"] == world.customer)
    assert row["headroom"] == "0.00"
    assert row["over_limit"] is True


def test_the_exposure_rolls_up_by_segment(db: Database, world: World) -> None:
    """A trade can be inside its limits account by account and still have no room."""
    from demurly.domain.credit_reporting import exposure
    from demurly.domain.registry import update_customer_terms

    _bill(db, world)
    update_customer_terms(
        db, actor="setup", code=world.customer, segment="nvocc", credit_limit_cents=5_000
    )
    payload = exposure(db)
    segments = {row["segment"]: row for row in payload["segments"]}
    assert segments["NVOCC"]["outstanding"] == "30.00"
    assert segments["NVOCC"]["headroom"] == "20.00"
    assert segments["NVOCC"]["over_limit_accounts"] == 0


def test_a_segment_can_carry_more_over_limit_accounts_than_another(
    db: Database, world: World
) -> None:
    """The count is what a manager asks about, not the money alone."""
    from demurly.domain.credit_reporting import exposure
    from demurly.domain.registry import register_customer, update_customer_terms

    _bill(db, world)
    register_customer(db, actor="setup", code="NVO1", name="Delta", segment="shipper")
    update_customer_terms(db, actor="setup", code=world.customer, segment="shipper")
    update_customer_terms(db, actor="setup", code=world.customer, credit_limit_cents=1_000)
    segments = {row["segment"]: row for row in exposure(db)["segments"]}
    assert segments["SHIPPER"]["over_limit_accounts"] == 1


def test_an_account_with_no_segment_is_counted_as_unassigned(db: Database, world: World) -> None:
    """The rollup must add up to the book."""
    from demurly.domain.credit_reporting import exposure

    _bill(db, world)
    payload = exposure(db)
    assert [row["segment"] for row in payload["segments"]] == ["unassigned"]


def test_the_segment_view_runs_from_the_parser(db: Database, world: World, capsys) -> None:
    """`report exposure --by-segment` answers with the segment column."""
    from demurly.cli.main import main
    from demurly.domain.registry import update_customer_terms

    _bill(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    capsys.readouterr()
    assert main(["--db", str(db.path), "report", "exposure", "--by-segment"]) == 0
    out = capsys.readouterr().out
    assert "NVOCC" in out
    assert out.splitlines()[0].startswith("segment")


def test_the_overdue_money_rolls_up_by_segment(db: Database, world: World) -> None:
    """The overdue money is a question about a trade as well as about an account."""
    from demurly.domain.exposure import overdue
    from demurly.domain.registry import update_customer_terms

    _bill(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    rows = overdue(db, as_of="2026-06-30")["by_segment"]
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["outstanding"] == "30.00"


def test_the_segment_overdue_runs_from_the_parser(db: Database, world: World, capsys) -> None:
    """`report overdue --by-segment` prints the segment column and keeps its exit code."""
    from demurly.cli.main import main
    from demurly.domain.registry import update_customer_terms

    _bill(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    capsys.readouterr()
    assert (
        main(["--db", str(db.path), "report", "overdue", "--as-of", "2026-06-30", "--by-segment"])
        == 1
    )
    out = capsys.readouterr().out
    assert "NVOCC" in out
    assert out.splitlines()[0].startswith("segment")
