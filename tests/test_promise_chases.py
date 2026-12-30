"""Chasing a promise: who asked, when, and what came of it."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promise_chases import chase_promise, promise_chases
from demurly.domain.promises import break_promise, keep_promise, promise_payment
from demurly.specs.enums import ChargeKind, ChaseChannel
from demurly.specs.errors import DemurlyError, ErrorCode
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


def _promise(db: Database, world: World, *, promised_on: str = "2026-06-01") -> dict:
    invoice = _invoice(db, world)
    return promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on=promised_on,
        amount="30.00",
    )


def test_a_chase_is_recorded_against_the_promise(db: Database, world: World) -> None:
    """The file has to say the customer was asked, and what they said."""
    promise = _promise(db, world)
    chase = chase_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        chased_on="2026-06-05",
        channel=ChaseChannel.CALL,
        note="said the cheque went out friday",
        next_on="2026-06-12",
    )
    assert chase["promise_id"] == int(promise["id"])
    assert chase["channel"] == "call"
    assert chase["next_on"] == "2026-06-12"
    assert chase["customer"] == world.customer
    log = promise_chases(db, as_of="2026-06-10")
    assert log["count"] == 1
    assert log["chases"][0]["days_since"] == 5
    assert log["due_again_count"] == 0


def test_a_chase_that_agreed_a_next_date_shows_as_due_again(db: Database, world: World) -> None:
    """A follow-up agreed for last week is work that is late today."""
    promise = _promise(db, world)
    chase_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        chased_on="2026-06-05",
        channel=ChaseChannel.EMAIL,
        next_on="2026-06-08",
    )
    log = promise_chases(db, as_of="2026-06-10")
    assert log["due_again_count"] == 1
    assert log["due_again"][0]["next_on"] == "2026-06-08"


def test_a_chase_cannot_agree_a_date_before_itself(db: Database, world: World) -> None:
    """A next chase in the past is a typo, not a plan."""
    promise = _promise(db, world)
    with pytest.raises(DemurlyError) as refused:
        chase_promise(
            db,
            actor="credit-control",
            promise_id=int(promise["id"]),
            chased_on="2026-06-05",
            channel=ChaseChannel.CALL,
            next_on="2026-06-01",
        )
    assert refused.value.code is ErrorCode.INVALID_VALUE


def test_a_kept_promise_takes_no_chase(db: Database, world: World) -> None:
    """The money arrived; chasing it again is work nobody needed."""
    promise = _promise(db, world)
    keep_promise(db, actor="credit-control", promise_id=int(promise["id"]), kept_on="2026-06-02")
    with pytest.raises(DemurlyError) as refused:
        chase_promise(
            db,
            actor="credit-control",
            promise_id=int(promise["id"]),
            chased_on="2026-06-05",
            channel=ChaseChannel.CALL,
        )
    assert "already settled" in str(refused.value)


def test_a_broken_promise_takes_no_chase(db: Database, world: World) -> None:
    """The promise was given up on, so the next step is not another call."""
    promise = _promise(db, world)
    break_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        broken_on="2026-06-03",
        reason="no answer",
    )
    with pytest.raises(DemurlyError):
        chase_promise(
            db,
            actor="credit-control",
            promise_id=int(promise["id"]),
            chased_on="2026-06-05",
            channel=ChaseChannel.LETTER,
        )


def test_the_log_can_answer_for_one_promise_or_one_customer(db: Database, world: World) -> None:
    """A controller opening a file wants that file's history, not the desk's."""
    promise = _promise(db, world)
    for day in ("2026-06-05", "2026-06-08"):
        chase_promise(
            db,
            actor="credit-control",
            promise_id=int(promise["id"]),
            chased_on=day,
            channel=ChaseChannel.CALL,
        )
    assert promise_chases(db, as_of="2026-06-10")["count"] == 2
    assert promise_chases(db, as_of="2026-06-10", promise_id=int(promise["id"]))["count"] == 2
    assert promise_chases(db, as_of="2026-06-10", promise_id=999)["count"] == 0
    mine = promise_chases(db, as_of="2026-06-10", customer_code=world.customer.lower())
    assert mine["count"] == 2
    assert mine["customers"] == [world.customer]


def test_the_log_can_start_from_a_day(db: Database, world: World) -> None:
    """A month-end review reads the chases made in the month."""
    promise = _promise(db, world)
    for day in ("2026-05-05", "2026-06-08"):
        chase_promise(
            db,
            actor="credit-control",
            promise_id=int(promise["id"]),
            chased_on=day,
            channel=ChaseChannel.CALL,
        )
    assert promise_chases(db, as_of="2026-06-10", since="2026-06-01")["count"] == 1
    assert promise_chases(db, as_of="2026-06-10", since="2026-06-01")["since"] == "2026-06-01"


def test_the_chase_commands_run_from_the_parser(db: Database, world: World, capsys) -> None:
    """A controller records a chase and reads the log without opening the database."""
    from demurly.cli.main import main

    promise = _promise(db, world)
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db.path),
                "promise",
                "chase",
                "--id",
                str(promise["id"]),
                "--on",
                "2026-06-05",
                "--channel",
                "call",
                "--note",
                "said friday",
                "--next",
                "2026-06-12",
                "--actor",
                "credit-control",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "channel\tcall" in out
    assert "next_on\t2026-06-12" in out
    assert main(["--db", str(db.path), "promise", "chases", "--as-of", "2026-06-10"]) == 0
    listing = capsys.readouterr().out
    assert world.customer in listing
    assert "count\t1" in listing
    assert (
        main(
            [
                "--db",
                str(db.path),
                "promise",
                "chase",
                "--id",
                str(promise["id"]),
                "--on",
                "2026-06-05",
                "--channel",
                "carrier-pigeon",
                "--actor",
                "credit-control",
            ]
        )
        == 2
    )


def test_a_chase_changes_the_call_the_desk_makes(db: Database, world: World) -> None:
    """A promise nobody chased is a different call from one already chased twice."""
    from demurly.domain.call_list import call_list

    promise = _promise(db, world)
    first = call_list(db, as_of="2026-06-30")["calls"][0]
    assert first["reason"] == "promise passed: nobody has chased it"
    assert first["promises_unchased"] == 1
    chase_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        chased_on="2026-06-20",
        channel=ChaseChannel.CALL,
    )
    after = call_list(db, as_of="2026-06-30")["calls"][0]
    assert after["promises_unchased"] == 0
    assert after["reason"] == "promise passed: ask for the date it went"


def test_the_summary_says_how_long_since_the_last_chase(db: Database, world: World) -> None:
    """The gap since the last call is the number a controller works from."""
    from demurly.domain.promises import promise_summary

    promise = _promise(db, world)
    chase_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        chased_on="2026-06-05",
        channel=ChaseChannel.WHATSAPP,
    )
    entry = promise_summary(db, as_of="2026-06-10")["standing"][0]
    assert entry["last_chased_on"] == "2026-06-05"
    assert entry["days_since_chase"] == 5
    assert promise_summary(db, as_of="2026-06-10")["unchased_late_count"] == 0


def test_a_promise_with_no_chase_says_so(db: Database, world: World) -> None:
    """Nothing in the summary should look like it was chased when it was not."""
    from demurly.domain.promises import promise_summary

    _promise(db, world)
    payload = promise_summary(db, as_of="2026-06-10")
    assert payload["standing"][0]["last_chased_on"] is None
    assert payload["standing"][0]["days_since_chase"] is None
    assert payload["unchased_late_count"] == 1


def test_the_metrics_count_the_follow_ups_that_came_due(db: Database, world: World) -> None:
    """A follow-up agreed for last week is work that is late today."""
    from demurly.domain.reporting import metrics

    promise = _promise(db, world)
    chase_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        chased_on="2026-06-05",
        channel=ChaseChannel.CALL,
        next_on="2026-06-08",
    )
    assert metrics(db, as_of="2026-06-10")["chases_due"] == 1
    assert metrics(db, as_of="2026-06-06")["chases_due"] == 0


def test_the_promise_csv_carries_the_last_chase(db: Database, world: World, tmp_path) -> None:
    """The controller's file says when each promise was last chased."""
    import csv

    from demurly.domain.csv_export_desk import export_promises

    promise = _promise(db, world)
    chase_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        chased_on="2026-06-05",
        channel=ChaseChannel.LETTER,
    )
    path = tmp_path / "promises.csv"
    export_promises(db, path=path)
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["last_chased_on"] == "2026-06-05"


def test_a_follow_up_agreed_for_later_is_not_due_yet(db: Database, world: World) -> None:
    """The list is today's work, not the week's plan unless asked."""
    from demurly.domain.promise_chases import chase_list

    promise = _promise(db, world)
    chase_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        chased_on="2026-06-05",
        channel=ChaseChannel.CALL,
        next_on="2026-06-20",
    )
    assert chase_list(db, as_of="2026-06-10")["count"] == 0
    planned = chase_list(db, as_of="2026-06-10", include_future=True)
    assert planned["count"] == 1
    assert planned["follow_ups"][0]["days_until"] == 10
    assert planned["follow_ups"][0]["overdue"] is False


def test_a_follow_up_that_has_passed_is_overdue(db: Database, world: World) -> None:
    """A date agreed for last week is work that is late today."""
    from demurly.domain.promise_chases import chase_list

    promise = _promise(db, world)
    chase_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        chased_on="2026-06-05",
        channel=ChaseChannel.CALL,
        next_on="2026-06-08",
    )
    payload = chase_list(db, as_of="2026-06-10")
    assert payload["count"] == 1
    assert payload["overdue_count"] == 1
    assert payload["follow_ups"][0]["days_until"] == -2


def test_the_follow_up_list_uses_the_latest_chase_on_each_promise(
    db: Database, world: World
) -> None:
    """Two chases, one next date: the file shows the standing agreement."""
    from demurly.domain.promise_chases import chase_list

    promise = _promise(db, world)
    chase_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        chased_on="2026-06-02",
        channel=ChaseChannel.CALL,
        next_on="2026-06-04",
    )
    chase_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        chased_on="2026-06-06",
        channel=ChaseChannel.EMAIL,
        next_on="2026-06-12",
    )
    rows = chase_list(db, as_of="2026-06-10", include_future=True)["follow_ups"]
    assert len(rows) == 1
    assert rows[0]["next_on"] == "2026-06-12"
    assert rows[0]["channel"] == "email"


def test_the_follow_ups_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """The week's chasing leaves as a file in the order it is worked."""
    import csv

    from demurly.domain.csv_export_registers import export_follow_ups

    promise = _promise(db, world)
    chase_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        chased_on="2026-06-05",
        channel=ChaseChannel.LETTER,
        next_on="2026-06-08",
    )
    path = tmp_path / "follow-ups.csv"
    result = export_follow_ups(db, path=path, as_of="2026-06-10")
    assert result["rows"] == 1
    assert result["overdue"] == 1
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["customer"] == world.customer
    assert rows[0]["next_on"] == "2026-06-08"
    assert rows[0]["days_until"] == "-2"


def test_the_follow_up_commands_run_from_the_parser(
    db: Database, world: World, tmp_path, capsys
) -> None:
    """Both the list and the file answer through the real parser."""
    from demurly.cli.main import main

    promise = _promise(db, world)
    chase_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        chased_on="2026-06-05",
        channel=ChaseChannel.CALL,
        next_on="2026-06-08",
    )
    capsys.readouterr()
    assert main(["--db", str(db.path), "promise", "follow-ups", "--as-of", "2026-06-10"]) == 0
    out = capsys.readouterr().out
    assert "overdue\t1" in out
    target = tmp_path / "follow-ups.csv"
    assert (
        main(
            [
                "--db",
                str(db.path),
                "export",
                "follow-ups",
                "--as-of",
                "2026-06-10",
                "--file",
                str(target),
            ]
        )
        == 0
    )
    assert "rows\t1" in capsys.readouterr().out
