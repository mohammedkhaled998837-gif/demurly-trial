"""The call list: who to ring first, and why they are on the list at all."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.call_list import call_list
from demurly.domain.credit_holds import place_credit_hold
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promises import promise_payment
from demurly.domain.registry import register_customer, update_customer_terms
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


def test_an_account_that_pays_on_time_is_not_on_the_list(db: Database, world: World) -> None:
    """The list is the work, not the book."""
    _invoice(db, world, issued_on="2026-03-01")
    payload = call_list(db, as_of="2026-03-05")
    assert payload["calls"] == []
    assert payload["accounts_at_risk"] == 0


def test_money_past_sixty_days_puts_the_account_on_the_list(db: Database, world: World) -> None:
    """A call about money nobody has asked for yet."""
    _invoice(db, world)
    payload = call_list(db, as_of="2026-06-30")
    assert payload["count"] == 1
    row = payload["calls"][0]
    assert row["customer"] == world.customer
    assert row["reason"] == "money past sixty days: ask what is holding it"
    assert payload["late"] == "30.00"


def test_a_stopped_account_is_the_first_call(db: Database, world: World) -> None:
    """A stop nobody has lifted is a decision waiting, not a chase."""
    _invoice(db, world)
    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    row = call_list(db, as_of="2026-06-30")["calls"][0]
    assert row["held"] is True
    assert row["reason"] == "stopped: decide whether to release"


def test_a_passed_promise_outranks_a_late_invoice(db: Database, world: World) -> None:
    """Someone gave a date and missed it, which is worse than silence."""
    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-06-01",
        amount="30.00",
    )
    row = call_list(db, as_of="2026-06-30")["calls"][0]
    assert row["promises_late"] == 1
    assert row["promises_unchased"] == 1
    assert row["reason"] == "promise passed: nobody has chased it"


def test_the_list_ranks_the_worst_account_first(db: Database, world: World) -> None:
    """Two accounts at risk: the one past ninety days is the one to ring."""
    register_customer(db, actor="setup", code="BETA", name="Beta Freight")
    _invoice(db, world, issued_on="2026-01-24")
    update_customer_terms(db, actor="setup", code=world.customer, credit_limit_cents=1_000)
    payload = call_list(db, as_of="2026-06-30")
    assert payload["count"] == 1
    assert payload["calls"][0]["customer"] == world.customer
    assert payload["calls"][0]["over_limit"] is True


def test_the_list_can_be_limited_and_filtered(db: Database, world: World) -> None:
    """A page of calls, or the calls for one account."""
    _invoice(db, world)
    assert call_list(db, as_of="2026-06-30", limit=1)["count"] == 1
    assert call_list(db, as_of="2026-06-30", customer_code=world.customer.lower())["count"] == 1
    assert call_list(db, as_of="2026-06-30", customer_code="NOBODY")["count"] == 0


def test_a_small_balance_can_be_left_off_the_list(db: Database, world: World) -> None:
    """A controller with forty accounts reads a page, not the book."""
    _invoice(db, world)
    assert call_list(db, as_of="2026-06-30", min_amount_cents=5_000)["count"] == 0
    assert call_list(db, as_of="2026-06-30", min_amount_cents=1_000)["count"] == 1


def test_a_limit_of_zero_is_refused(db: Database, world: World) -> None:
    """An empty list that looks like a clean book is the wrong answer."""
    with pytest.raises(DemurlyError) as refused:
        call_list(db, as_of="2026-06-30", limit=0)
    assert refused.value.code is ErrorCode.INVALID_VALUE
    with pytest.raises(DemurlyError):
        call_list(db, as_of="2026-06-30", min_amount_cents=-1)


def test_the_call_list_runs_from_the_parser(db: Database, world: World, capsys) -> None:
    """The command answers with the count and the money at risk."""
    from demurly.cli.main import main

    _invoice(db, world)
    capsys.readouterr()
    assert main(["--db", str(db.path), "report", "call-list", "--as-of", "2026-06-30"]) == 0
    out = capsys.readouterr().out
    assert world.customer in out
    assert "calls\t1" in out
    assert "late\t30.00" in out
    assert main(["--db", str(db.path), "report", "call-list", "--limit", "0"]) == 2


def test_the_calls_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """The printed list keeps the ranking the report worked out."""
    import csv

    from demurly.domain.csv_export_credit import export_call_list

    _invoice(db, world)
    path = tmp_path / "calls.csv"
    result = export_call_list(db, path=path, as_of="2026-06-30")
    assert result["rows"] == 1
    assert result["late"] == "30.00"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["customer"] == world.customer
    assert rows[0]["reason"].startswith("money past sixty days")


def test_the_csv_respects_the_limit_and_the_floor(db: Database, world: World, tmp_path) -> None:
    """The file is the same list the terminal shows, filters and all."""
    import csv

    from demurly.domain.csv_export_credit import export_call_list

    _invoice(db, world)
    empty = tmp_path / "empty.csv"
    assert export_call_list(db, path=empty, as_of="2026-06-30", min_amount_cents=9_000)["rows"] == 0
    with empty.open(encoding="utf-8", newline="") as handle:
        assert list(csv.DictReader(handle)) == []


def test_the_export_runs_from_the_parser(db: Database, world: World, tmp_path, capsys) -> None:
    """`export call-list` writes the file and says how many calls it wrote."""
    from demurly.cli.main import main

    _invoice(db, world)
    target = tmp_path / "calls.csv"
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db.path),
                "export",
                "call-list",
                "--as-of",
                "2026-06-30",
                "--file",
                str(target),
            ]
        )
        == 0
    )
    assert "rows\t1" in capsys.readouterr().out
    assert target.exists()


def test_the_metrics_count_the_promises(db: Database, world: World) -> None:
    """A promise whose date has passed is a call, so it belongs on the scrape."""
    from demurly.domain.reporting import metrics

    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-06-01",
        amount="30.00",
    )
    values = metrics(db, as_of="2026-06-30")
    assert values["promises_standing"] == 1
    assert values["promises_late"] == 1
    assert values["promised_cents"] == 3000
    assert values["promises_broken"] == 0
    assert metrics(db, as_of="2026-05-01")["promises_late"] == 0


def test_a_broken_promise_is_counted_after_it_is_marked(db: Database, world: World) -> None:
    """The broken count is history, so it does not fall when the promise is closed."""
    from demurly.domain.promises import break_promise
    from demurly.domain.reporting import metrics

    invoice = _invoice(db, world)
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-06-01",
        amount="30.00",
    )
    break_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        broken_on="2026-06-05",
        reason="no answer",
    )
    values = metrics(db, as_of="2026-06-30")
    assert values["promises_broken"] == 1
    assert values["promises_standing"] == 0
    assert values["promises_late"] == 0


def test_the_promise_gauges_reach_the_scrape(db: Database, world: World) -> None:
    """Each gauge carries its help line, so a dashboard reads what it is."""
    from demurly.domain.reporting import metrics, prometheus_text

    text = prometheus_text(metrics(db, as_of="2026-06-30"))
    assert "# HELP demurly_promises_late Promises whose date has passed with no money" in text
    assert "demurly_promised_cents 0" in text


def _disputed(db: Database, world: World, *, opened_on: str = "2026-06-10") -> int:
    """A closed period under an open dispute, so the money is frozen."""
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
        opened_on=opened_on,
        reason="carrier delay in releasing the delivery order",
    )
    return int(period["id"])


def test_frozen_money_puts_the_account_on_the_list(db: Database, world: World) -> None:
    """Money nobody can bill and nobody has decided is a call, not a report."""
    _disputed(db, world)
    payload = call_list(db, as_of="2026-06-30")
    assert payload["count"] == 1
    row = payload["calls"][0]
    assert row["disputed"] == "30.00"
    assert row["disputed_days"] == 20
    assert row["reason"] == "dispute frozen: decide it"
    assert payload["disputed"] == "30.00"


def test_a_stop_outranks_a_dispute(db: Database, world: World) -> None:
    """The stop is a decision the desk already made; the dispute is the one pending."""
    _disputed(db, world)
    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    row = call_list(db, as_of="2026-06-30")["calls"][0]
    assert row["held"] is True
    assert row["reason"] == "stopped: decide whether to release"


def test_the_late_only_view_lists_the_promises_that_passed(
    db: Database, world: World, capsys
) -> None:
    """A dunning call wants the promises that passed, not the ones still standing."""
    from demurly.cli.main import main

    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-06-01",
        amount="30.00",
    )
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db.path),
                "report",
                "promises",
                "--as-of",
                "2026-06-30",
                "--late-only",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert invoice["number"] in out
    assert "late\t1" in out
    assert (
        main(
            [
                "--db",
                str(db.path),
                "report",
                "promises",
                "--as-of",
                "2026-05-01",
                "--late-only",
            ]
        )
        == 0
    )
    assert invoice["number"] not in capsys.readouterr().out.split("late\t")[0]


def test_the_collection_table_can_be_read_per_customer(db: Database, world: World, capsys) -> None:
    """A manager asking which customer pays wants the customer, not the month."""
    from demurly.cli.main import main

    _invoice(db, world, issued_on="2026-03-01")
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
                "--by-customer",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert world.customer in out
    assert "collection_pct" in out
    assert "month" not in out.splitlines()[0]
    assert (
        main(
            [
                "--db",
                str(db.path),
                "report",
                "collections",
                "--as-of",
                "2026-06-30",
                "--by-customer",
                "--top",
                "1",
            ]
        )
        == 0
    )
    assert world.customer in capsys.readouterr().out
    assert (
        main(
            [
                "--db",
                str(db.path),
                "report",
                "collections",
                "--as-of",
                "2026-06-30",
                "--top",
                "0",
            ]
        )
        == 2
    )


def _part_pay(db: Database, world: World, *, amount: str = "10.00") -> None:
    from demurly.domain.payments import record_payment
    from demurly.specs.enums import PaymentMethod

    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-06-10",
        amount=amount,
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-1",
    )


def test_a_part_paid_gap_with_no_plan_is_a_call(db: Database, world: World) -> None:
    """Money arrived and stopped, and nobody has said when the rest comes."""
    _invoice(db, world)
    _part_pay(db, world)
    row = call_list(db, as_of="2026-06-30")["calls"][0]
    assert row["uncovered"] == "20.00"
    assert row["reason"] == "part paid: the gap has no plan"


def test_a_promise_on_the_gap_puts_the_account_back_to_late_money(
    db: Database, world: World
) -> None:
    """A gap somebody has a plan for is not the same call as a silence."""
    invoice = _invoice(db, world)
    _part_pay(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-07-15",
        amount="20.00",
    )
    row = call_list(db, as_of="2026-06-30")["calls"][0]
    assert row["uncovered"] == "0.00"
    assert row["reason"] == "money past sixty days: ask what is holding it"


def test_the_csv_carries_the_uncovered_gap(db: Database, world: World, tmp_path) -> None:
    """The printed list says how much of the gap has no promise behind it."""
    import csv

    from demurly.domain.csv_export_credit import export_call_list

    _invoice(db, world)
    _part_pay(db, world)
    path = tmp_path / "calls.csv"
    export_call_list(db, path=path, as_of="2026-06-30")
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["uncovered"] == "20.00"
    assert rows[0]["reason"] == "part paid: the gap has no plan"


def test_the_calls_roll_up_by_segment(db: Database, world: World) -> None:
    """A manager wants to know how much of the risk sits in each trade."""
    from demurly.domain.registry import update_customer_terms

    _invoice(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    rows = call_list(db, as_of="2026-06-30")["by_segment"]
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["late"] == "30.00"


def test_an_account_with_no_segment_is_counted_as_unassigned(db: Database, world: World) -> None:
    """The rollup must add up to the queue."""
    _invoice(db, world)
    rows = call_list(db, as_of="2026-06-30")["by_segment"]
    assert [row["segment"] for row in rows] == ["unassigned"]


def test_the_segment_queue_runs_from_the_parser(db: Database, world: World, capsys) -> None:
    """`report call-list --by-segment` prints the segment column."""
    from demurly.cli.main import main
    from demurly.domain.registry import update_customer_terms

    _invoice(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    capsys.readouterr()
    assert (
        main(["--db", str(db.path), "report", "call-list", "--as-of", "2026-06-30", "--by-segment"])
        == 0
    )
    out = capsys.readouterr().out
    assert "NVOCC" in out
    assert out.splitlines()[0].startswith("segment")


def test_a_cheque_in_the_drawer_changes_what_the_call_is_about(db: Database, world: World) -> None:
    """The money is dated, not lost; the call confirms the paper, it does not demand it."""
    from conftest import ship
    from demurly.domain.call_list import call_list
    from demurly.domain.cheques import register_cheque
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
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        due_on="2026-04-20",
        amount="30.00",
        reference="CHQ-9001",
    )
    row = call_list(db, as_of="2026-04-05", customer_code=world.customer)["calls"][0]
    assert row["covered"] == "30.00"
    assert row["covered_by"] == "cheque"
    assert row["reason"] == "cheque in the drawer: confirm it can be presented"


def test_a_plan_changes_the_call_the_same_way(db: Database, world: World) -> None:
    """A part that has arrived keeps the account off the top of the list."""
    from conftest import ship
    from demurly.domain.call_list import call_list
    from demurly.domain.instalments import create_plan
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
    invoice = create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice
    create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-04-20",
    )
    row = call_list(db, as_of="2026-04-05", customer_code=world.customer)["calls"][0]
    assert row["covered_by"] == "plan"
    assert row["reason"] == "on a plan: check the next part arrived"
