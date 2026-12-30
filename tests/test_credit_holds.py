"""Credit stops: a person stopping an account, and the review obeying the stop."""

from __future__ import annotations

import pytest

from conftest import World
from demurly.domain.credit_holds import credit_holds, place_credit_hold, release_credit_hold
from demurly.domain.credit_reporting import credit_review
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import register_customer
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _invoice(db: Database, world: World, *, issued_on: str = "2026-01-24") -> dict:
    from conftest import ship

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


def test_a_hold_is_placed_with_the_day_and_the_reason(db: Database, world: World) -> None:
    """Whoever lifts the stop later needs to know what it was for."""
    hold = place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced twice",
        placed_on="2026-03-01",
    )
    assert hold["customer"] == world.customer
    assert hold["placed_on"] == "2026-03-01"
    assert hold["reason"] == "cheque bounced twice"
    assert hold["open"] is True
    register = credit_holds(db)
    assert register["count"] == 1
    assert register["customers"] == [world.customer]


def test_a_second_hold_on_the_same_account_is_refused(db: Database, world: World) -> None:
    """Two open stops give two people two different reasons to release."""
    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    with pytest.raises(DemurlyError) as refused:
        place_credit_hold(
            db, actor="desk", customer_code=world.customer.lower(), reason="another reason"
        )
    assert refused.value.code is ErrorCode.TRANSITION_BLOCKED
    assert "already on hold" in str(refused.value)


def test_a_hold_needs_a_reason(db: Database, world: World) -> None:
    """A stop nobody can explain is a stop nobody can lift."""
    with pytest.raises(DemurlyError):
        place_credit_hold(db, actor="desk", customer_code=world.customer, reason="   ")


def test_releasing_keeps_the_record(db: Database, world: World) -> None:
    """A lifted stop stays in the register with who lifted it."""
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-03-01",
    )
    released = release_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="settled in full",
        released_on="2026-03-10",
    )
    assert released["open"] is False
    assert released["released_on"] == "2026-03-10"
    assert released["release_reason"] == "settled in full"
    assert credit_holds(db)["count"] == 0
    everything = credit_holds(db, open_only=False)
    assert everything["count"] == 1
    assert everything["holds"][0]["days_held"] == 9


def test_releasing_an_account_that_is_not_held_is_refused(db: Database, world: World) -> None:
    """A release that quietly does nothing reads as though someone cleared it."""
    with pytest.raises(DemurlyError) as refused:
        release_credit_hold(db, actor="desk", customer_code=world.customer)
    assert refused.value.code is ErrorCode.NOT_FOUND


def test_the_review_holds_a_stopped_account_that_owes_nothing(db: Database, world: World) -> None:
    """A stop placed by hand outranks an empty ledger."""
    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="pending dispute"
    )
    review = credit_review(db, as_of="2026-03-01")
    row = review["customers"][0]
    assert row["customer"] == world.customer
    assert row["held"] is True
    assert row["hold_reason"] == "pending dispute"
    assert row["verdict"] == "hold"
    assert review["holds"] == [world.customer]


def test_a_lifted_hold_stops_holding_the_account(db: Database, world: World) -> None:
    """The review follows the register, not the history of it."""
    _invoice(db, world, issued_on="2026-03-01")
    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="pending dispute"
    )
    release_credit_hold(db, actor="credit-control", customer_code=world.customer)
    review = credit_review(db, as_of="2026-03-05")
    assert review["customers"][0]["held"] is False
    assert review["customers"][0]["verdict"] == "ok"


def test_a_hold_is_placed_and_lifted_from_the_parser(db: Database, world: World, capsys) -> None:
    """The desk places and lifts a stop without opening the database."""
    from demurly.cli.main import main

    assert (
        main(
            [
                "--db",
                str(db.path),
                "credit",
                "hold",
                "--customer",
                world.customer,
                "--reason",
                "cheque bounced",
                "--actor",
                "credit-control",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert world.customer in out
    assert "cheque bounced" in out
    assert main(["--db", str(db.path), "credit", "holds"]) == 0
    listing = capsys.readouterr().out
    assert world.customer in listing
    assert "count\t1" in listing
    assert (
        main(
            [
                "--db",
                str(db.path),
                "credit",
                "release",
                "--customer",
                world.customer,
                "--reason",
                "settled",
                "--actor",
                "credit-control",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["--db", str(db.path), "credit", "holds"]) == 0
    assert "count\t0" in capsys.readouterr().out


def test_an_unknown_customer_is_refused_from_the_parser(db: Database, capsys) -> None:
    """A stop on a customer code nobody has is a typo, not a stop."""
    from demurly.cli.main import main

    assert (
        main(
            [
                "--db",
                str(db.path),
                "credit",
                "hold",
                "--customer",
                "NOBODY",
                "--reason",
                "cheque bounced",
                "--actor",
                "credit-control",
            ]
        )
        == 2
    )
    assert "NOBODY" in capsys.readouterr().err


def test_the_register_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """The credit meeting needs the reasons, not only the codes."""
    import csv

    from demurly.domain.csv_export_credit import export_credit_holds

    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced twice",
        placed_on="2026-03-01",
    )
    path = tmp_path / "holds.csv"
    result = export_credit_holds(db, path=path, open_only=False)
    assert result["rows"] == 1
    assert result["customers"] == [world.customer]
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["customer"] == world.customer
    assert rows[0]["reason"] == "cheque bounced twice"
    assert rows[0]["placed_by"] == "credit-control"
    assert rows[0]["released_on"] == ""


def test_the_csv_can_leave_out_the_lifted_stops(db: Database, world: World, tmp_path) -> None:
    """A lifted stop is history; the working list is the open ones."""
    import csv

    from demurly.domain.csv_export_credit import export_credit_holds

    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    release_credit_hold(db, actor="credit-control", customer_code=world.customer, reason="settled")
    open_path = tmp_path / "open.csv"
    assert export_credit_holds(db, path=open_path)["rows"] == 0
    with open_path.open(encoding="utf-8", newline="") as handle:
        assert list(csv.DictReader(handle)) == []
    history_path = tmp_path / "history.csv"
    assert export_credit_holds(db, path=history_path, open_only=False)["rows"] == 1


def test_the_export_runs_from_the_parser(db: Database, world: World, tmp_path, capsys) -> None:
    """`export credit-holds` writes the file and reports how many lines it wrote."""
    from demurly.cli.main import main

    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    target = tmp_path / "holds.csv"
    assert main(["--db", str(db.path), "export", "credit-holds", "--file", str(target)]) == 0
    out = capsys.readouterr().out
    assert "rows\t1" in out
    assert target.exists()


def test_a_stopped_account_takes_no_new_invoice(db: Database, world: World) -> None:
    """The register has to stop the billing run, not only colour a report."""
    from conftest import ship

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    with pytest.raises(DemurlyError) as refused:
        create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    assert refused.value.code is ErrorCode.INVOICE_STATE
    assert "on credit hold" in str(refused.value)


def test_the_desk_can_bill_a_stopped_account_if_it_says_why(db: Database, world: World) -> None:
    """A relationship can be worth the exposure, but only out loud."""
    from conftest import ship

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    with pytest.raises(DemurlyError) as refused:
        create_invoice(
            db,
            actor="desk",
            customer_code=world.customer,
            issued_on="2026-01-24",
            allow_held=True,
        )
    assert refused.value.code is ErrorCode.MISSING_FIELD
    outcome = create_invoice(
        db,
        actor="desk",
        customer_code=world.customer,
        issued_on="2026-01-24",
        allow_held=True,
        hold_reason="carrier agreed to pay the arrears this week",
    )
    assert outcome.invoice["customer_code"] == world.customer


def test_the_override_is_refused_from_the_parser(db: Database, world: World, capsys) -> None:
    """The parser carries the two options through to the guard."""
    from conftest import ship
    from demurly.cli.main import main

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db.path),
                "invoice",
                "create",
                "--customer",
                world.customer,
                "--issued",
                "2026-01-24",
                "--actor",
                "desk",
            ]
        )
        == 1
    )
    assert "on credit hold" in capsys.readouterr().err


def test_the_register_counts_what_is_standing(db: Database, world: World) -> None:
    """A controller wants the number of stops and the age of the oldest one."""
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-01-01",
    )
    payload = credit_holds(db)
    assert payload["summary"]["open"] == 1
    assert payload["summary"]["closed"] == 0
    assert payload["summary"]["oldest_days"] > 0


def test_a_stop_can_be_asked_for_only_when_it_has_stood_long_enough(
    db: Database, world: World
) -> None:
    """The weekly review reads the stops nobody lifted, not the whole register."""
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-01-01",
    )
    assert credit_holds(db, stale_days=7)["count"] == 1
    assert credit_holds(db, stale_days=7)["summary"]["stale"] == 1
    far = credit_holds(db, stale_days=100_000)
    assert far["count"] == 0
    assert far["summary"]["open"] == 1
    assert far["summary"]["stale"] == 0


def test_a_negative_stale_window_is_refused(db: Database, world: World) -> None:
    """A window that ends before it starts would quietly show nothing."""
    with pytest.raises(DemurlyError) as refused:
        credit_holds(db, stale_days=-1)
    assert refused.value.code is ErrorCode.INVALID_VALUE


def test_the_stale_window_reaches_the_csv(db: Database, world: World, tmp_path) -> None:
    """The file the meeting reads carries the same filter as the terminal."""
    import csv

    from demurly.domain.csv_export_credit import export_credit_holds

    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-01-01",
    )
    path = tmp_path / "stale.csv"
    result = export_credit_holds(db, path=path, stale_days=100_000)
    assert result["rows"] == 0
    assert result["stale_days"] == 100_000
    assert result["summary"]["open"] == 1
    with path.open(encoding="utf-8", newline="") as handle:
        assert list(csv.DictReader(handle)) == []


def test_the_stale_window_runs_from_the_parser(db: Database, world: World, capsys) -> None:
    """`credit holds --stale` shows the count and the oldest stop."""
    from demurly.cli.main import main

    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-01-01",
    )
    capsys.readouterr()
    assert main(["--db", str(db.path), "credit", "holds", "--stale", "100000"]) == 0
    out = capsys.readouterr().out
    assert "count\t0" in out
    assert "open\t1" in out
    assert main(["--db", str(db.path), "credit", "holds", "--stale", "-2"]) == 2


def test_a_stop_records_what_the_account_owed_when_it_was_placed(
    db: Database, world: World
) -> None:
    """Six months later the question is whether the stop is still proportionate."""
    _invoice(db, world, issued_on="2026-03-01")
    hold = place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-03-02",
    )
    assert hold["exposure"] == "30.00"
    register = credit_holds(db)
    assert register["holds"][0]["exposure"] == "30.00"


def test_a_stop_on_an_account_that_owes_nothing_records_nothing(db: Database, world: World) -> None:
    """A stop over a dispute is not about money, and the record should say so."""
    hold = place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="pending dispute"
    )
    assert hold["exposure"] == "0.00"


def test_the_csv_carries_the_exposure(db: Database, world: World, tmp_path) -> None:
    """The meeting reads the same number the terminal shows."""
    import csv

    from demurly.domain.csv_export_credit import export_credit_holds

    _invoice(db, world, issued_on="2026-03-01")
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-03-02",
    )
    path = tmp_path / "holds.csv"
    export_credit_holds(db, path=path)
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["exposure"] == "30.00"


def test_the_exposure_shows_on_the_terminal(db: Database, world: World, capsys) -> None:
    """Whoever lifts the stop sees what was owed when it went on."""
    from demurly.cli.main import main

    _invoice(db, world, issued_on="2026-03-01")
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db.path),
                "credit",
                "hold",
                "--customer",
                world.customer,
                "--reason",
                "cheque bounced",
                "--on",
                "2026-03-02",
                "--actor",
                "credit-control",
            ]
        )
        == 0
    )
    assert "exposure\t30.00" in capsys.readouterr().out


def test_the_metrics_carry_the_credit_figures(db: Database, world: World) -> None:
    """A stop should be on the same scrape as the counters, not in a report."""
    from demurly.domain.reporting import metrics

    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-03-01",
    )
    values = metrics(db, as_of="2026-03-10")
    assert values["credit_holds_open"] == 1
    assert values["credit_hold_oldest_days"] == 9
    assert values["credit_late_cents"] == 0


def test_the_metrics_count_the_money_past_sixty_days(db: Database, world: World) -> None:
    """Late money is the figure that moves before a bad debt does."""
    from demurly.domain.reporting import metrics

    _invoice(db, world, issued_on="2026-01-24")
    values = metrics(db, as_of="2026-06-30")
    assert values["credit_late_invoices"] == 1
    assert values["credit_late_cents"] == 3000
    assert metrics(db, as_of="2026-02-01")["credit_late_invoices"] == 0


def test_the_credit_figures_reach_the_scrape(db: Database, world: World) -> None:
    """The exposition text names each gauge with a help line."""
    from demurly.domain.reporting import metrics, prometheus_text

    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    text = prometheus_text(metrics(db, as_of="2026-03-10"))
    assert "# HELP demurly_credit_holds_open Accounts stopped by hand" in text
    assert "demurly_credit_holds_open 1" in text
    assert "# TYPE demurly_credit_late_cents gauge" in text


def test_the_metrics_command_shows_the_credit_gauges(db: Database, world: World, capsys) -> None:
    """`report metrics` is what a scrape actually reads."""
    from demurly.cli.main import main

    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    capsys.readouterr()
    assert main(["--db", str(db.path), "report", "metrics"]) == 0
    out = capsys.readouterr().out
    assert "demurly_credit_holds_open 1" in out
    assert "demurly_credit_late_invoices 0" in out


def test_the_statement_says_the_account_is_stopped(db: Database, world: World) -> None:
    """A customer asking why an order was refused should read the reason."""
    from demurly.domain.statement import statement

    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-03-01",
    )
    payload = statement(db, customer_code=world.customer, as_of="2026-03-10")
    assert payload["held_account"] is True
    assert payload["hold_since"] == "2026-03-01"
    assert payload["hold_reason"] == "cheque bounced"


def test_a_stop_placed_after_the_statement_day_is_not_on_it(db: Database, world: World) -> None:
    """A statement dated before the stop must not read as though it was always there."""
    from demurly.domain.statement import statement

    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-03-01",
    )
    payload = statement(db, customer_code=world.customer, as_of="2026-02-01")
    assert payload["held_account"] is False
    assert payload["hold_reason"] == ""


def test_a_lifted_stop_leaves_the_statement_alone(db: Database, world: World) -> None:
    """The statement answers for today, not for the history of the account."""
    from demurly.domain.statement import statement

    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    release_credit_hold(db, actor="credit-control", customer_code=world.customer)
    assert statement(db, customer_code=world.customer, as_of="2026-03-10")["held_account"] is False


def test_the_statement_export_carries_the_stop(db: Database, world: World, tmp_path) -> None:
    """The file a customer is sent answers the same question as the terminal."""
    from demurly.domain.csv_export_accounting import export_statement

    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-03-01",
    )
    path = tmp_path / "statement.csv"
    result = export_statement(db, path=path, customer_code=world.customer, as_of="2026-03-10")
    assert result["held_account"] is True
    assert result["hold_reason"] == "cheque bounced"


def test_the_statement_shows_the_stop_on_the_terminal(db: Database, world: World, capsys) -> None:
    """`report statement` names the stop and the day it started."""
    from demurly.cli.main import main

    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-03-01",
    )
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db.path),
                "statement",
                "--customer",
                world.customer,
                "--as-of",
                "2026-03-10",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "held_account\t2026-03-01\tcheque bounced" in out


def test_a_stop_falls_in_an_age_band(db: Database, world: World) -> None:
    """A stop a week old and one a quarter old are not the same problem."""
    from demurly.domain.credit_holds import hold_age_band

    assert hold_age_band(0) == "0-7"
    assert hold_age_band(7) == "0-7"
    assert hold_age_band(8) == "8-30"
    assert hold_age_band(30) == "8-30"
    assert hold_age_band(31) == "31-90"
    assert hold_age_band(90) == "31-90"
    assert hold_age_band(91) == "90+"


def test_the_register_ages_the_standing_stops(db: Database, world: World) -> None:
    """The ageing table is what a manager reads before the review."""
    register_customer(db, actor="setup", code="BETA", name="Beta Freight")
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-01-01",
    )
    place_credit_hold(db, actor="credit-control", customer_code="BETA", reason="pending dispute")
    payload = credit_holds(db)
    bands = {row["band"]: row["holds"] for row in payload["ageing"]}
    assert bands["90+"] == 1
    assert bands["0-7"] == 1
    assert payload["holds"][0]["age_band"] in ("0-7", "90+")
    assert sum(bands.values()) == payload["summary"]["open"]


def test_the_age_band_reaches_the_csv(db: Database, world: World, tmp_path) -> None:
    """The meeting file says how old each stop is, not only when it started."""
    import csv

    from demurly.domain.csv_export_credit import export_credit_holds

    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-01-01",
    )
    path = tmp_path / "holds.csv"
    export_credit_holds(db, path=path)
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["age_band"] == "90+"


def test_the_ageing_shows_on_the_terminal(db: Database, world: World, capsys) -> None:
    """`credit holds` prints the bands under the register."""
    from demurly.cli.main import main

    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="cheque bounced",
        placed_on="2026-01-01",
    )
    capsys.readouterr()
    assert main(["--db", str(db.path), "credit", "holds"]) == 0
    out = capsys.readouterr().out
    assert "age_band" in out
    assert "90+\t1" in out
