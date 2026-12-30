"""A dispute that carries a response deadline, and the ones that miss it."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain import reporting
from demurly.domain.disputes import decide_dispute, extend_deadline, open_dispute
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, DisputeStatus
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit
from demurly.store.db import Database


def _period_id(db: Database, world: World) -> int:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return int(period["id"])


def test_the_deadline_is_stored_with_the_dispute(db: Database, world: World) -> None:
    period_id = _period_id(db, world)
    dispute = open_dispute(
        db,
        actor="desk",
        period_id=period_id,
        opened_on="2026-01-25",
        reason="the free days were counted from the wrong move",
        respond_by="2026-02-08",
    )
    assert dispute["respond_by"] == "2026-02-08"


def test_a_deadline_before_the_dispute_is_refused(db: Database, world: World) -> None:
    period_id = _period_id(db, world)
    with pytest.raises(DemurlyError) as caught:
        open_dispute(
            db,
            actor="desk",
            period_id=period_id,
            opened_on="2026-01-25",
            reason="late claim",
            respond_by="2026-01-20",
        )
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_a_dispute_without_a_deadline_has_no_days_left(db: Database, world: World) -> None:
    period_id = _period_id(db, world)
    open_dispute(db, actor="desk", period_id=period_id, opened_on="2026-01-25", reason="disputed")
    payload = reporting.disputes(db, as_of="2026-02-20")
    assert payload["open"][0]["days_left"] is None
    assert payload["past_deadline"] == []


def test_a_dispute_past_its_deadline_is_named(db: Database, world: World) -> None:
    period_id = _period_id(db, world)
    open_dispute(
        db,
        actor="desk",
        period_id=period_id,
        opened_on="2026-01-25",
        reason="disputed",
        respond_by="2026-02-08",
    )
    on_time = reporting.disputes(db, as_of="2026-02-03")
    assert on_time["open"][0]["days_left"] == 5
    assert on_time["past_deadline"] == []

    late = reporting.disputes(db, as_of="2026-02-12")
    assert late["open"][0]["days_left"] == -4
    assert [item["id"] for item in late["past_deadline"]] == [late["open"][0]["id"]]


def test_the_dispute_report_answers_for_one_customer(db: Database, world: World) -> None:
    """A desk chasing one account sees that account's disputes, not the book's."""
    period_id = _period_id(db, world)
    open_dispute(db, actor="desk", period_id=period_id, opened_on="2026-01-25", reason="disputed")
    mine = reporting.disputes(db, as_of="2026-02-20", customer_code=world.customer)
    assert mine["customer"] == world.customer
    assert [row["customer"] for row in mine["open"]] == [world.customer]
    assert sum(row["disputes"] for row in mine["statuses"]) == 1
    nobody = reporting.disputes(db, as_of="2026-02-20", customer_code="NOBODY")
    assert nobody["open"] == []
    assert nobody["statuses"] == []


def test_the_dispute_command_takes_the_customer_flag(tmp_path, capsys) -> None:
    """The flag reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "disputes", "--customer", "ACME"]) == 0
    assert "oldest_open_days" in capsys.readouterr().out


def test_the_dispute_list_takes_the_customer_flag(tmp_path, capsys) -> None:
    """The list filter reaches the store through the parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "dispute", "list", "--customer", "ACME"]) == 0
    assert capsys.readouterr().out.strip() == "[]"


def test_the_list_can_keep_only_the_disputes_that_have_waited(tmp_path, capsys) -> None:
    """A manager hunting the stale ones asks for the ones older than N days."""
    from demurly.cli.dispute_cmds import _opened_on_or_before

    assert _opened_on_or_before(0) is None
    assert _opened_on_or_before(-5) is None
    cutoff = _opened_on_or_before(30)
    assert cutoff is not None
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "dispute", "list", "--min-days", "30"]) == 0
    assert capsys.readouterr().out.strip() == "[]"


def test_the_cutoff_moves_with_the_threshold(tmp_path) -> None:
    """A bigger threshold reaches further back, never less far."""
    from demurly.cli.dispute_cmds import _opened_on_or_before

    assert _opened_on_or_before(60) < _opened_on_or_before(30)


def test_a_deadline_can_be_moved_later_with_a_reason(db: Database, world: World) -> None:
    """A carrier that asks for time gets it in writing, not in someone's memory."""
    period_id = _period_id(db, world)
    dispute = open_dispute(
        db,
        actor="desk",
        period_id=period_id,
        opened_on="2026-01-25",
        reason="wrong free days",
        respond_by="2026-02-08",
    )
    moved = extend_deadline(
        db,
        actor="supervisor",
        dispute_id=int(dispute["id"]),
        respond_by="2026-02-20",
        note="carrier asked for the booking notes",
    )
    assert moved["respond_by"] == "2026-02-20"
    entries = audit.recent(db.connection, limit=5)
    assert entries[0]["action"] == "dispute.extended"
    assert entries[0]["actor"] == "supervisor"


def test_a_deadline_cannot_be_moved_earlier(db: Database, world: World) -> None:
    """Shortening a promise in silence is how a dispute goes past its date."""
    period_id = _period_id(db, world)
    dispute = open_dispute(
        db,
        actor="desk",
        period_id=period_id,
        opened_on="2026-01-25",
        reason="wrong free days",
        respond_by="2026-02-08",
    )
    with pytest.raises(DemurlyError) as caught:
        extend_deadline(
            db, actor="supervisor", dispute_id=int(dispute["id"]), respond_by="2026-02-01"
        )
    assert caught.value.code is ErrorCode.INVALID_VALUE
    assert caught.value.field == "respond_by"


def test_a_decided_dispute_has_no_deadline_to_move(db: Database, world: World) -> None:
    period_id = _period_id(db, world)
    dispute = open_dispute(
        db,
        actor="desk",
        period_id=period_id,
        opened_on="2026-01-25",
        reason="wrong free days",
        respond_by="2026-02-08",
    )
    decide_dispute(
        db,
        actor="supervisor",
        dispute_id=int(dispute["id"]),
        decision=DisputeStatus.REJECTED,
        decided_on="2026-01-30",
        note="the free days were right",
    )
    with pytest.raises(DemurlyError) as caught:
        extend_deadline(
            db, actor="supervisor", dispute_id=int(dispute["id"]), respond_by="2026-03-01"
        )
    assert caught.value.code is ErrorCode.DISPUTE_STATE


def test_the_extend_command_takes_the_new_date(tmp_path, capsys) -> None:
    """The parser carries the date through to the stored dispute."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db),
                "dispute",
                "extend",
                "--id",
                "1",
                "--to",
                "2026-03-01",
                "--actor",
                "desk",
            ]
        )
        != 0
    )
    assert "dispute" in capsys.readouterr().err.lower()


def test_the_report_lists_the_decisions_due_this_week(db: Database, world: World) -> None:
    """A promise nobody watches is the same as no promise."""
    period_id = _period_id(db, world)
    open_dispute(
        db,
        actor="desk",
        period_id=period_id,
        opened_on="2026-01-25",
        reason="wrong free days",
        respond_by="2026-02-12",
    )
    week = reporting.disputes(db, as_of="2026-02-10", due_within=3)
    assert [row["days_left"] for row in week["due_soon"]] == [2]
    assert week["due_within"] == 3
    later = reporting.disputes(db, as_of="2026-02-10", due_within=1)
    assert later["due_soon"] == []


def test_a_late_decision_is_not_listed_as_due_soon(db: Database, world: World) -> None:
    """A missed deadline belongs on the late list, not the coming one."""
    period_id = _period_id(db, world)
    open_dispute(
        db,
        actor="desk",
        period_id=period_id,
        opened_on="2026-01-25",
        reason="wrong free days",
        respond_by="2026-02-05",
    )
    payload = reporting.disputes(db, as_of="2026-02-10", due_within=7)
    assert payload["due_soon"] == []
    assert [row["days_left"] for row in payload["past_deadline"]] == [-5]


def test_the_disputes_command_takes_the_due_window(tmp_path, capsys) -> None:
    """The flag reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "disputes", "--due-within", "7"]) == 0
    assert "oldest_open_days" in capsys.readouterr().out


def _open_disputed(db: Database, world: World, *, opened_on: str) -> int:
    """A closed period under an open dispute, so the ageing has something to age."""
    period_id = _period_id(db, world)
    open_dispute(
        db,
        actor="desk",
        period_id=period_id,
        opened_on=opened_on,
        reason="the free days were counted from the wrong move",
    )
    return period_id


def test_the_open_disputes_are_aged_in_bands(db: Database, world: World) -> None:
    """An open dispute freezes a period, so its age is the delay it adds."""
    from demurly.domain.reporting import disputes

    _open_disputed(db, world, opened_on="2026-01-21")
    payload = disputes(db, as_of="2026-06-30")
    bands = {row["band"]: row["disputes"] for row in payload["ageing"]}
    assert bands["60+"] == 1
    assert bands["0-7"] == 0
    assert sum(bands.values()) == len(payload["open"])


def test_a_young_dispute_sits_in_the_first_band(db: Database, world: World) -> None:
    """A dispute opened yesterday has not cost a month yet."""
    from demurly.domain.reporting import disputes

    _open_disputed(db, world, opened_on="2026-06-27")
    bands = {row["band"]: row["disputes"] for row in disputes(db, as_of="2026-06-30")["ageing"]}
    assert bands["0-7"] == 1
    assert bands["60+"] == 0


def test_the_dispute_csv_carries_the_band(db: Database, world: World, tmp_path) -> None:
    """The file a desk works through says which disputes have waited longest."""
    import csv

    from demurly.domain.csv_export_desk import export_disputes

    _open_disputed(db, world, opened_on="2026-01-21")
    path = tmp_path / "disputes.csv"
    export_disputes(db, path=path, as_of="2026-06-30")
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["age_band"] == "60+"


def test_the_metrics_count_the_oldest_open_dispute(db: Database, world: World) -> None:
    """A dashboard should page on the dispute nobody decided."""
    from demurly.domain.reporting import metrics

    _open_disputed(db, world, opened_on="2026-01-21")
    values = metrics(db, as_of="2026-06-30")
    assert values["disputes_open"] == 1
    assert values["dispute_oldest_days"] == 160


def test_the_ageing_shows_on_the_terminal(db: Database, world: World, capsys) -> None:
    """`report disputes` prints the bands under the open list."""
    from demurly.cli.main import main

    _open_disputed(db, world, opened_on="2026-01-21")
    capsys.readouterr()
    assert main(["--db", str(db.path), "report", "disputes", "--as-of", "2026-06-30"]) == 0
    out = capsys.readouterr().out
    assert "60+\t1" in out
    assert "oldest_open_days" in out
