"""The credit review: four reports' answers on one line per account."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.credit_reporting import credit_review
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promises import promise_payment
from demurly.domain.registry import update_customer_terms
from demurly.specs.enums import ChargeKind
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


def test_a_customer_paying_on_time_is_ok(db: Database, world: World) -> None:
    """Nothing late, nothing over the limit: keep trading."""
    _invoice(db, world, issued_on="2026-03-01")
    review = credit_review(db, as_of="2026-03-05")
    assert review["customers"][0]["verdict"] == "ok"
    assert review["holds"] == []
    assert review["watches"] == []


def test_money_past_sixty_days_puts_the_account_on_watch(db: Database, world: World) -> None:
    """Late money is the first reason a controller stops and looks."""
    _invoice(db, world)
    review = credit_review(db, as_of="2026-06-30")
    assert review["customers"][0]["verdict"] == "watch"
    assert review["customers"][0]["late"] == "30.00"
    assert review["watches"] == [world.customer]


def test_a_breach_of_the_limit_puts_the_account_on_hold(db: Database, world: World) -> None:
    """Over the limit is the one verdict a booking cannot argue with."""
    _invoice(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, credit_limit_cents=1_000)
    review = credit_review(db, as_of="2026-03-01")
    assert review["customers"][0]["verdict"] == "hold"
    assert review["holds"] == [world.customer]


def test_the_review_carries_the_promises_and_the_allowance(db: Database, world: World) -> None:
    """A promise and an allowance both change what the desk expects to collect."""
    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-06-20",
        amount="30.00",
    )
    review = credit_review(db, as_of="2026-06-30")
    row = review["customers"][0]
    assert row["promised"] == "30.00"
    assert row["provision"] == "15.00"
    assert row["expected"] == "0.00"


def test_the_review_can_be_asked_for_one_customer(db: Database, world: World) -> None:
    """A controller asking about one account should not read the whole book."""
    _invoice(db, world)
    mine = credit_review(db, as_of="2026-03-01", customer_code=world.customer.lower())
    assert mine["customer"] == world.customer
    assert [row["customer"] for row in mine["customers"]] == [world.customer]
    assert credit_review(db, as_of="2026-03-01", customer_code="NOBODY")["customers"] == []


def test_the_review_runs_from_the_parser_and_exits_on_a_hold(tmp_path, capsys) -> None:
    """A scripted credit stop reads the exit code, not the words."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "credit-review"]) == 0
    out = capsys.readouterr().out
    assert "holds\tnone" in out
    assert "verdict" in out


def test_the_review_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """The controller works the phone from a file, not from the terminal."""
    import csv

    from demurly.domain.csv_export_credit import export_credit_review

    _invoice(db, world)
    path = tmp_path / "credit.csv"
    result = export_credit_review(db, path=path, as_of="2026-06-30")
    assert result["rows"] == 1
    assert result["watches"] == [world.customer]
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["customer"] == world.customer
    assert rows[0]["verdict"] == "watch"
    assert rows[0]["late"] == "30.00"


def test_the_csv_can_hold_only_the_accounts_on_hold(db: Database, world: World, tmp_path) -> None:
    """A credit stop wants the holds alone, not the whole book."""
    import csv

    from demurly.domain.csv_export_credit import export_credit_review

    _invoice(db, world)
    path = tmp_path / "holds.csv"
    result = export_credit_review(db, path=path, as_of="2026-03-01", only="hold")
    assert result["rows"] == 0
    assert result["only"] == "hold"
    with path.open(encoding="utf-8", newline="") as handle:
        assert list(csv.DictReader(handle)) == []
    update_customer_terms(db, actor="setup", code=world.customer, credit_limit_cents=1_000)
    path.unlink()
    held = export_credit_review(db, path=path, as_of="2026-03-01", only="HOLD")
    assert held["rows"] == 1


def test_an_unknown_verdict_is_refused(db: Database, world: World, tmp_path) -> None:
    """A typo in the filter should not silently write an empty file."""
    import pytest

    from demurly.domain.csv_export_credit import export_credit_review

    with pytest.raises(ValueError, match="unknown verdict"):
        export_credit_review(db, path=tmp_path / "x.csv", as_of="2026-03-01", only="hol")


def test_the_export_runs_from_the_parser(tmp_path, capsys) -> None:
    """The command writes the file and says how many lines it wrote."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    target = tmp_path / "credit.csv"
    assert (
        main(
            [
                "--db",
                str(db),
                "export",
                "credit-review",
                "--as-of",
                "2026-03-01",
                "--file",
                str(target),
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "rows\t0" in out
    assert target.exists()
    assert (
        main(
            [
                "--db",
                str(db),
                "export",
                "credit-review",
                "--as-of",
                "2026-03-01",
                "--only",
                "nope",
                "--file",
                str(target),
            ]
        )
        == 2
    )


def test_the_review_can_show_one_verdict_at_a_time(db: Database, world: World) -> None:
    """A credit meeting works one list: the holds, then the watches."""
    _invoice(db, world)
    holds_only = credit_review(db, as_of="2026-06-30", only="hold")
    assert holds_only["customers"] == []
    assert holds_only["only"] == "hold"
    watches = credit_review(db, as_of="2026-06-30", only="WATCH")
    assert [row["customer"] for row in watches["customers"]] == [world.customer]
    assert credit_review(db, as_of="2026-06-30", only="ok")["customers"] == []


def test_an_unknown_verdict_is_refused_by_the_review(db: Database, world: World) -> None:
    """A typo in the filter must not read as "nothing to do"."""
    import pytest

    from demurly.specs.errors import DemurlyError, ErrorCode

    with pytest.raises(DemurlyError) as refused:
        credit_review(db, as_of="2026-03-01", only="hol")
    assert refused.value.code is ErrorCode.INVALID_VALUE


def test_the_review_says_how_long_a_stop_has_stood(db: Database, world: World) -> None:
    """A stop with no age on it is a stop nobody reviews."""
    from demurly.domain.credit_holds import place_credit_hold

    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="pending dispute",
        placed_on="2026-03-01",
    )
    row = credit_review(db, as_of="2026-03-15")["customers"][0]
    assert row["held_since"] == "2026-03-01"
    assert row["days_held"] == 14


def test_the_review_filter_runs_from_the_parser(db: Database, world: World, capsys) -> None:
    """The terminal takes the same filter the report does."""
    from demurly.cli.main import main

    _invoice(db, world)
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db.path),
                "report",
                "credit-review",
                "--as-of",
                "2026-06-30",
                "--only",
                "watch",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert world.customer in out
    assert "days_held" in out


def test_the_verdicts_can_be_counted_per_segment(db: Database, world: World) -> None:
    """Two holds inside one trade is a decision about that trade."""
    from demurly.domain.credit_holds import place_credit_hold
    from demurly.domain.registry import update_customer_terms

    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    rows = credit_review(db, as_of="2026-03-01")["by_segment"]
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["accounts"] == 1
    assert rows[0]["holds"] == 1
    assert rows[0]["watches"] == 0


def test_an_account_with_no_segment_is_counted_as_unassigned(db: Database, world: World) -> None:
    """The rollup must add up to the review."""
    _invoice(db, world)
    rows = credit_review(db, as_of="2026-06-30")["by_segment"]
    assert [row["segment"] for row in rows] == ["unassigned"]
    assert rows[0]["watches"] == 1


def test_the_segment_view_runs_from_the_parser_and_still_exits_on_a_hold(
    db: Database, world: World, capsys
) -> None:
    """The exit code a morning script reads does not depend on the view."""
    from demurly.cli.main import main
    from demurly.domain.credit_holds import place_credit_hold

    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    capsys.readouterr()
    assert main(["--db", str(db.path), "report", "credit-review", "--by-segment"]) == 1
    out = capsys.readouterr().out
    assert "unassigned" in out
    assert out.splitlines()[0].startswith("segment")


def test_the_review_can_be_written_per_segment(db: Database, world: World, tmp_path) -> None:
    """The credit meeting reads the trade; the accounts belong to whoever chases."""
    import csv

    from demurly.domain.credit_holds import place_credit_hold
    from demurly.domain.csv_export_credit import export_credit_review
    from demurly.domain.registry import update_customer_terms

    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    path = tmp_path / "review.csv"
    result = export_credit_review(db, path=path, as_of="2026-03-01", by_segment=True)
    assert result["rows"] == 1
    assert result["by_segment"] is True
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["holds"] == "1"


def test_the_segment_review_export_runs_from_the_parser(
    db: Database, world: World, tmp_path, capsys
) -> None:
    """`export credit-review --by-segment` writes the counted file."""
    from demurly.cli.main import main
    from demurly.domain.registry import update_customer_terms

    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    target = tmp_path / "review.csv"
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db.path),
                "export",
                "credit-review",
                "--as-of",
                "2026-03-01",
                "--by-segment",
                "--file",
                str(target),
            ]
        )
        == 0
    )
    assert "rows\t1" in capsys.readouterr().out
    assert target.exists()
