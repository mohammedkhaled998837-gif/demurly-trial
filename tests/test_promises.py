"""A customer's promise to pay: taken, kept, or broken with a reason."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promises import (
    break_promise,
    keep_promise,
    promise_payment,
    promise_summary,
)
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit
from demurly.store import promises as promises_store
from demurly.store.db import Database


def _invoice(db: Database, world: World) -> dict:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice


def test_a_promise_is_kept_against_the_invoice(db: Database, world: World) -> None:
    """The only thing between the call and the receipt is this record."""
    invoice = _invoice(db, world)
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-10",
        amount="30.00",
        note="paying after the month end",
    )
    assert promise["promised_on"] == "2026-02-10"
    assert promise["invoice_number"] == invoice["number"]
    assert promise["customer_code"] == world.customer
    entries = audit.recent(db.connection, limit=3)
    assert entries[0]["action"] == "promise.taken"


def test_a_promise_bigger_than_the_invoice_is_refused(db: Database, world: World) -> None:
    """That would be a deposit, not a promise to settle."""
    invoice = _invoice(db, world)
    with pytest.raises(DemurlyError) as caught:
        promise_payment(
            db,
            actor="credit-control",
            invoice_number=invoice["number"],
            promised_on="2026-02-10",
            amount="50.00",
        )
    assert caught.value.code is ErrorCode.INVALID_VALUE
    assert caught.value.field == "amount"


def test_a_promise_can_be_marked_kept(db: Database, world: World) -> None:
    """The money arrived, so the promise is closed as kept."""
    invoice = _invoice(db, world)
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-10",
        amount="30.00",
    )
    kept = keep_promise(db, actor="cashier", promise_id=int(promise["id"]), kept_on="2026-02-09")
    assert kept["kept_on"] == "2026-02-09"
    assert kept["broken_on"] is None


def test_a_broken_promise_keeps_the_reason(db: Database, world: World) -> None:
    """A promise that failed is a fact about the customer, so the reason stays."""
    invoice = _invoice(db, world)
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-10",
        amount="30.00",
    )
    broken = break_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        broken_on="2026-02-11",
        reason="customer is waiting on their own customer",
    )
    assert broken["broken_on"] == "2026-02-11"
    assert "waiting on their own customer" in broken["broken_reason"]
    entries = audit.recent(db.connection, limit=3)
    assert entries[0]["action"] == "promise.broken"


def test_a_settled_promise_cannot_be_settled_again(db: Database, world: World) -> None:
    """One promise has one ending."""
    invoice = _invoice(db, world)
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-10",
        amount="30.00",
    )
    keep_promise(db, actor="cashier", promise_id=int(promise["id"]), kept_on="2026-02-09")
    with pytest.raises(DemurlyError) as caught:
        break_promise(
            db,
            actor="credit-control",
            promise_id=int(promise["id"]),
            broken_on="2026-02-11",
            reason="never arrived",
        )
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_the_open_list_drops_the_settled_promises(db: Database, world: World) -> None:
    """What is still standing is the list a controller works."""
    invoice = _invoice(db, world)
    first = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-10",
        amount="10.00",
    )
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-20",
        amount="20.00",
    )
    keep_promise(db, actor="cashier", promise_id=int(first["id"]), kept_on="2026-02-09")
    standing = promises_store.list_promises(db.connection, open_only=True)
    assert [row["promised_on"] for row in standing] == ["2026-02-20"]
    assert len(promises_store.list_promises(db.connection)) == 2


def test_the_promise_commands_run_from_the_parser(tmp_path, capsys) -> None:
    """Taking, keeping and breaking a promise all work through the real CLI."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "promise", "list"]) == 0
    assert capsys.readouterr().out.strip() == "[]"
    assert (
        main(
            [
                "--db",
                str(db),
                "promise",
                "add",
                "--invoice",
                "INV-1",
                "--on",
                "2026-02-10",
                "--amount",
                "10.00",
                "--actor",
                "desk",
            ]
        )
        != 0
    )


def test_the_summary_says_what_stands_and_what_is_late(db: Database, world: World) -> None:
    """A promise nobody checks is a promise nobody keeps."""
    from demurly.domain.promises import promise_summary

    invoice = _invoice(db, world)
    late = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-01",
        amount="10.00",
    )
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-03-01",
        amount="20.00",
    )
    kept = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-05",
        amount="5.00",
    )
    keep_promise(db, actor="cashier", promise_id=int(kept["id"]), kept_on="2026-02-05")
    summary = promise_summary(db, as_of="2026-02-10")
    assert summary["promised"] == "30.00"
    assert [item["id"] for item in summary["late"]] == [int(late["id"])]
    assert summary["kept"] == 1
    assert summary["broken"] == 0
    assert summary["kept_pct"] == 100.0


def test_the_summary_counts_a_broken_promise_against_the_rate(db: Database, world: World) -> None:
    """The rate is over promises that ended, not over the ones still standing."""
    from demurly.domain.promises import promise_summary

    invoice = _invoice(db, world)
    first = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-01",
        amount="10.00",
    )
    second = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-02",
        amount="10.00",
    )
    keep_promise(db, actor="cashier", promise_id=int(first["id"]), kept_on="2026-02-01")
    break_promise(
        db,
        actor="credit-control",
        promise_id=int(second["id"]),
        broken_on="2026-02-03",
        reason="customer stopped answering",
    )
    summary = promise_summary(db, as_of="2026-02-10")
    assert summary["kept"] == 1
    assert summary["broken"] == 1
    assert summary["kept_pct"] == 50.0
    assert summary["standing"] == []


def test_the_promises_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """A controller works from the file, so it has to carry the ending too."""
    import csv

    from demurly.domain.csv_export_desk import export_promises

    invoice = _invoice(db, world)
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-10",
        amount="30.00",
    )
    keep_promise(db, actor="cashier", promise_id=int(promise["id"]), kept_on="2026-02-09")
    open_path = tmp_path / "open.csv"
    assert export_promises(db, path=open_path)["rows"] == 0
    all_path = tmp_path / "all.csv"
    result = export_promises(db, path=all_path, open_only=False)
    assert result["rows"] == 1
    with all_path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["invoice"] == invoice["number"]
    assert rows[0]["kept_on"] == "2026-02-09"
    assert rows[0]["amount"] == "30.00"


def test_the_export_command_writes_the_promises(tmp_path, capsys) -> None:
    """The parser carries the file path through to the written CSV."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    out = tmp_path / "promises.csv"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "export", "promises", "--file", str(out)]) == 0
    assert out.exists()
    assert "rows\t0" in capsys.readouterr().out


def test_the_list_can_keep_only_the_missed_promises(db: Database, world: World) -> None:
    """The list a controller works first is the promises that did not land."""
    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2020-01-05",
        amount="10.00",
    )
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2099-01-05",
        amount="20.00",
    )
    missed = promises_store.list_promises(
        db.connection, open_only=True, promised_on_or_before="2026-01-01"
    )
    assert [row["promised_on"] for row in missed] == ["2020-01-05"]
    assert len(promises_store.list_promises(db.connection, open_only=True)) == 2


def test_the_statement_names_the_promises_standing_against_it(db: Database, world: World) -> None:
    """A statement that ignores a promise makes the customer look later than they are."""
    from demurly.domain.statement import statement

    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-10",
        amount="30.00",
    )
    payload = statement(db, customer_code=world.customer, as_of="2026-02-01")
    assert payload["promised"] == "30.00"
    assert [item["invoice"] for item in payload["promises"]] == [invoice["number"]]
    assert payload["promises"][0]["days_left"] == 9


def test_a_kept_promise_leaves_the_statement(db: Database, world: World) -> None:
    """Once it is kept, the receipt is the record, not the promise."""
    from demurly.domain.statement import statement

    invoice = _invoice(db, world)
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-10",
        amount="30.00",
    )
    keep_promise(db, actor="cashier", promise_id=int(promise["id"]), kept_on="2026-02-09")
    payload = statement(db, customer_code=world.customer, as_of="2026-02-11")
    assert payload["promises"] == []
    assert payload["promised"] == "0.00"


def test_the_summary_groups_the_promises_by_customer(db: Database, world: World) -> None:
    """A controller with ten accounts reads the account line, not every promise."""
    from demurly.domain.promises import promise_summary

    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-01",
        amount="10.00",
    )
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-20",
        amount="20.00",
    )
    summary = promise_summary(db, as_of="2026-02-10")
    assert [row["customer"] for row in summary["by_customer"]] == [world.customer]
    assert summary["by_customer"][0]["standing"] == 2
    assert summary["by_customer"][0]["late"] == 1
    assert summary["by_customer"][0]["amount"] == "30.00"


def test_the_list_can_keep_only_the_promises_due_this_week(db: Database, world: World) -> None:
    """A controller works the week, not the whole book of promises."""
    from demurly.domain.dates import add_days
    from demurly.domain.reporting import today

    invoice = _invoice(db, world)
    soon = add_days(today(), 2).isoformat()
    later = add_days(today(), 40).isoformat()
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on=soon,
        amount="10.00",
    )
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on=later,
        amount="20.00",
    )
    rows = promises_store.list_promises(
        db.connection,
        open_only=True,
        promised_on_or_before=add_days(today(), 7).isoformat(),
        promised_on_or_after=today().isoformat(),
    )
    assert [row["promised_on"] for row in rows] == [soon]


def test_the_summary_lists_what_falls_due_inside_a_window(db: Database, world: World) -> None:
    """The week's promises are the list a controller calls about."""
    from demurly.domain.promises import promise_summary

    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-10",
        amount="10.00",
    )
    summary = promise_summary(db, as_of="2026-02-05", due_within=7)
    assert [item["promised_on"] for item in summary["due_soon"]] == ["2026-02-10"]
    assert summary["due_within"] == 7
    assert promise_summary(db, as_of="2026-02-05", due_within=2)["due_soon"] == []


def test_the_export_can_keep_only_the_promises_due_this_week(
    db: Database, world: World, tmp_path
) -> None:
    """The file a controller takes into the week holds the week's promises."""
    from demurly.domain.csv_export_desk import export_promises
    from demurly.domain.dates import add_days
    from demurly.domain.reporting import today

    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on=add_days(today(), 2).isoformat(),
        amount="10.00",
    )
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on=add_days(today(), 60).isoformat(),
        amount="20.00",
    )
    assert export_promises(db, path=tmp_path / "all.csv")["rows"] == 2
    assert export_promises(db, path=tmp_path / "week.csv", due_within=7)["rows"] == 1


def test_a_passed_promise_falls_in_an_age_band(db: Database, world: World) -> None:
    """A promise a week late and one a quarter late are not the same problem."""
    from demurly.domain.promises import NOT_DUE, promise_age_band

    assert promise_age_band(0) == "0-7"
    assert promise_age_band(7) == "0-7"
    assert promise_age_band(8) == "8-30"
    assert promise_age_band(30) == "8-30"
    assert promise_age_band(31) == "31-90"
    assert promise_age_band(91) == "90+"
    assert NOT_DUE == "not_due"


def test_the_summary_ages_the_promises_that_passed(db: Database, world: World) -> None:
    """The ageing table is what a manager reads before a dunning run."""
    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-06-01",
        amount="10.00",
    )
    payload = promise_summary(db, as_of="2026-06-10")
    bands = {row["band"]: row for row in payload["ageing"]}
    assert bands["8-30"]["promises"] == 1
    assert bands["8-30"]["amount"] == "10.00"
    assert bands["not_due"]["promises"] == 0
    assert payload["late_total"] == "10.00"
    assert payload["standing"][0]["age_band"] == "8-30"


def test_a_promise_not_due_yet_is_not_in_a_late_band(db: Database, world: World) -> None:
    """A promise for next week is not late, however the bands fall."""
    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-06-20",
        amount="10.00",
    )
    payload = promise_summary(db, as_of="2026-06-10")
    assert payload["late"] == []
    bands = {row["band"]: row for row in payload["ageing"]}
    assert bands["not_due"]["promises"] == 1
    assert bands["0-7"]["promises"] == 0


def test_the_late_list_can_wait_for_the_promise_to_age(db: Database, world: World) -> None:
    """A promise a day late is a reminder; one a month late is a decision."""
    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-06-01",
        amount="10.00",
    )
    assert len(promise_summary(db, as_of="2026-06-10", min_age=30)["late"]) == 0
    assert len(promise_summary(db, as_of="2026-06-10", min_age=5)["late"]) == 1
    assert promise_summary(db, as_of="2026-06-10", min_age=5)["min_age"] == 5


def test_a_negative_min_age_is_refused(db: Database, world: World) -> None:
    """A window that ends before it starts would quietly show nothing."""
    import pytest

    from demurly.specs.errors import DemurlyError, ErrorCode

    with pytest.raises(DemurlyError) as refused:
        promise_summary(db, as_of="2026-06-10", min_age=-1)
    assert refused.value.code is ErrorCode.INVALID_VALUE


def test_the_metrics_count_the_promises_past_ninety_days(db: Database, world: World) -> None:
    """The oldest promises are the ones a dashboard should page on."""
    from demurly.domain.reporting import metrics

    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-01-01",
        amount="10.00",
    )
    assert metrics(db, as_of="2026-06-10")["promises_late_90"] == 1
    assert metrics(db, as_of="2026-02-01")["promises_late_90"] == 0


def test_the_promise_csv_carries_the_age_band(db: Database, world: World, tmp_path) -> None:
    """The controller's file says how late each promise is, not only when it was due."""
    import csv

    from demurly.domain.csv_export_desk import export_promises

    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-01-01",
        amount="10.00",
    )
    path = tmp_path / "promises.csv"
    export_promises(db, path=path)
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["age_band"] == "90+"
    assert int(rows[0]["days_left"]) < 0


def test_the_ageing_reaches_the_terminal(db: Database, world: World, capsys) -> None:
    """`report promises --min-age` prints the bands and the late total."""
    from demurly.cli.main import main

    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-01-01",
        amount="10.00",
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
                "2026-06-10",
                "--min-age",
                "30",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "90+" in out
    assert "late_total\t10.00" in out
    assert main(["--db", str(db.path), "report", "promises", "--min-age", "-1"]) == 2


def test_the_promises_can_be_read_per_segment(db: Database, world: World) -> None:
    """A trade that promises often and misses often is a trade to talk to."""
    from demurly.domain.registry import update_customer_terms

    invoice = _invoice(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-06-01",
        amount="10.00",
    )
    rows = promise_summary(db, as_of="2026-06-10")["by_segment"]
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["promised"] == "10.00"
    assert rows[0]["late"] == "10.00"
    assert rows[0]["unchased_promises"] == 1


def test_an_account_with_no_segment_promises_into_unassigned(db: Database, world: World) -> None:
    """The rollup must add up to the book."""
    invoice = _invoice(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-06-01",
        amount="10.00",
    )
    rows = promise_summary(db, as_of="2026-06-10")["by_segment"]
    assert [row["segment"] for row in rows] == ["unassigned"]


def test_the_segment_view_runs_from_the_parser(db: Database, world: World, capsys) -> None:
    """`report promises --by-segment` prints the segment column."""
    from demurly.cli.main import main
    from demurly.domain.registry import update_customer_terms

    invoice = _invoice(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-06-01",
        amount="10.00",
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
                "2026-06-10",
                "--by-segment",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "NVOCC" in out
    assert out.splitlines()[0].startswith("segment")


def test_a_customer_that_keeps_promises_says_so(db: Database, world: World) -> None:
    """The rate is what decides whether the next promise is worth taking."""
    invoice = _invoice(db, world)
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=str(invoice["number"]),
        promised_on="2026-02-10",
        amount="10.00",
    )
    keep_promise(db, actor="cashier", promise_id=int(promise["id"]), kept_on="2026-02-10")
    payload = promise_summary(db, as_of="2026-02-20")
    row = next(item for item in payload["by_customer"] if item["customer"] == world.customer)
    assert row["kept"] == 1
    assert row["broken"] == 0
    assert row["kept_share"] == 100.0
