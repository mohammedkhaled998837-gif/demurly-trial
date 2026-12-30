"""The dunning run: who gets a reminder, who gets a letter, who gets stopped."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.credit_holds import place_credit_hold
from demurly.domain.dunning import dunning
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promise_chases import chase_promise
from demurly.domain.promises import promise_payment
from demurly.specs.enums import ChargeKind, ChaseChannel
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


def test_an_account_that_owes_nothing_is_not_in_the_run(db: Database, world: World) -> None:
    """The run is the work, not the book."""
    assert dunning(db, as_of="2026-06-30")["customers"] == []


def test_an_invoice_paid_on_time_is_not_in_the_run(db: Database, world: World) -> None:
    """A customer who pays is not chased."""
    from demurly.domain.payments import record_payment
    from demurly.specs.enums import PaymentMethod

    _invoice(db, world, issued_on="2026-06-01")
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-06-20",
        amount="30.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-1",
    )
    assert dunning(db, as_of="2026-06-30")["customers"] == []


def test_the_action_follows_the_age_of_the_oldest_invoice(db: Database, world: World) -> None:
    """Thirty days is a call, ninety is a letter and a stop."""
    _invoice(db, world)
    young = dunning(db, as_of="2026-04-05")["customers"][0]
    assert young["action"] == "call"
    early = dunning(db, as_of="2026-03-10")["customers"][0]
    assert early["action"] == "reminder"
    old = dunning(db, as_of="2026-06-30")["customers"][0]
    assert old["action"] == "escalate: letter and a stop"


def test_a_stopped_account_is_still_asked_for_the_money(db: Database, world: World) -> None:
    """A stop is not a settlement: the money is still owed."""
    _invoice(db, world)
    place_credit_hold(
        db, actor="credit-control", customer_code=world.customer, reason="cheque bounced"
    )
    payload = dunning(db, as_of="2026-03-10")
    assert payload["count"] == 1
    assert payload["customers"][0]["stopped"] is True
    assert payload["customers"][0]["action"] == "escalate: letter and a stop"
    assert dunning(db, as_of="2026-03-10", include_stopped=False)["customers"] == []


def test_the_run_can_skip_the_customers_just_chased(db: Database, world: World) -> None:
    """Nobody should be chased twice in a week by two different people."""
    invoice = _invoice(db, world)
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-06-01",
        amount="30.00",
    )
    chase_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        chased_on="2026-06-28",
        channel=ChaseChannel.CALL,
    )
    row = dunning(db, as_of="2026-06-30")["customers"][0]
    assert row["last_chased_on"] == "2026-06-28"
    assert row["days_since_chase"] == 2
    assert dunning(db, as_of="2026-06-30", quiet_days=7)["customers"] == []
    assert dunning(db, as_of="2026-06-30", quiet_days=1)["count"] == 1


def test_the_run_counts_what_it_will_send(db: Database, world: World) -> None:
    """A manager wants the number of letters before they are printed."""
    _invoice(db, world)
    payload = dunning(db, as_of="2026-06-30")
    actions = {row["action"]: row["customers"] for row in payload["actions"]}
    assert actions["escalate: letter and a stop"] == 1
    assert payload["outstanding"] == "30.00"
    assert payload["customers"][0]["invoices"] == 1
    assert payload["customers"][0]["outstanding"] == "30.00"


def test_the_run_can_wait_for_the_money_to_age(db: Database, world: World) -> None:
    """A desk that reminds at fifteen days should not be given the one-day list."""
    _invoice(db, world)
    assert dunning(db, as_of="2026-03-10", min_days=30)["customers"] == []
    assert dunning(db, as_of="2026-03-10", min_days=5)["count"] == 1


def test_a_negative_window_is_refused(db: Database, world: World) -> None:
    """A window that ends before it starts would quietly show nothing."""
    with pytest.raises(DemurlyError) as refused:
        dunning(db, as_of="2026-06-30", min_days=-1)
    assert refused.value.code is ErrorCode.INVALID_VALUE
    with pytest.raises(DemurlyError):
        dunning(db, as_of="2026-06-30", quiet_days=-1)


def test_the_run_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """The file is the run itself: whoever works it sends what it says."""
    import csv

    from demurly.domain.csv_export_registers import export_dunning

    _invoice(db, world)
    path = tmp_path / "dunning.csv"
    result = export_dunning(db, path=path, as_of="2026-06-30")
    assert result["rows"] == 1
    assert result["outstanding"] == "30.00"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["customer"] == world.customer
    assert rows[0]["action"] == "escalate: letter and a stop"
    assert rows[0]["last_chased_on"] == ""


def test_the_run_commands_run_from_the_parser(db: Database, world: World, tmp_path, capsys) -> None:
    """Both the report and the export answer through the real parser."""
    from demurly.cli.main import main

    _invoice(db, world)
    capsys.readouterr()
    assert main(["--db", str(db.path), "report", "dunning", "--as-of", "2026-06-30"]) == 0
    out = capsys.readouterr().out
    assert world.customer in out
    assert "escalate: letter and a stop" in out
    assert "customers\t1" in out
    target = tmp_path / "dunning.csv"
    assert (
        main(
            [
                "--db",
                str(db.path),
                "export",
                "dunning",
                "--as-of",
                "2026-06-30",
                "--file",
                str(target),
            ]
        )
        == 0
    )
    assert "rows\t1" in capsys.readouterr().out
    assert main(["--db", str(db.path), "report", "dunning", "--min-days", "-1"]) == 2


def test_the_run_rolls_up_by_segment(db: Database, world: World) -> None:
    """A manager wants to know how many letters a trade is about to get."""
    from demurly.domain.registry import update_customer_terms

    _invoice(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    rows = dunning(db, as_of="2026-06-30")["by_segment"]
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["outstanding"] == "30.00"


def test_an_account_with_no_segment_is_counted_as_unassigned(db: Database, world: World) -> None:
    """The rollup must add up to the run."""
    _invoice(db, world)
    rows = dunning(db, as_of="2026-06-30")["by_segment"]
    assert [row["segment"] for row in rows] == ["unassigned"]


def test_the_segment_run_runs_from_the_parser(db: Database, world: World, capsys) -> None:
    """`report dunning --by-segment` prints the segment column."""
    from demurly.cli.main import main
    from demurly.domain.registry import update_customer_terms

    _invoice(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    capsys.readouterr()
    assert (
        main(["--db", str(db.path), "report", "dunning", "--as-of", "2026-06-30", "--by-segment"])
        == 0
    )
    out = capsys.readouterr().out
    assert "NVOCC" in out
    assert out.splitlines()[0].startswith("segment")
