"""The money an open dispute is holding back, and the accounts it belongs to."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain import held as held_report
from demurly.domain.disputes import decide_dispute, open_dispute
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, DisputeStatus
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _disputed_period(db: Database, world: World, *, opened_on: str = "2026-01-21") -> int:
    """A closed period under an open dispute, ready for the report."""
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


def test_the_held_report_totals_the_frozen_period(db: Database, world: World) -> None:
    """A disputed period is money the desk can neither bill nor write off."""
    period_id = _disputed_period(db, world)
    payload = held_report.held(db, as_of="2026-02-20")
    assert payload["held"] == "30.00"
    assert payload["held_cents"] == 3000
    assert [row["customer"] for row in payload["customers"]] == [world.customer]
    assert payload["customers"][0]["disputes"] == 1
    assert payload["disputes"][0]["id"] == period_id
    assert payload["disputes"][0]["charge_kind"] == ChargeKind.DEMURRAGE.value


def test_the_held_report_counts_the_days_the_money_has_waited(db: Database, world: World) -> None:
    """Age is the delay the dispute is adding, so it is the number a manager reads."""
    _disputed_period(db, world, opened_on="2026-01-21")
    payload = held_report.held(db, as_of="2026-02-20")
    assert payload["disputes"][0]["days_open"] == 30
    assert payload["customers"][0]["oldest_days"] == 30


def test_a_decided_dispute_stops_holding_money(db: Database, world: World) -> None:
    """Once the waiver is recorded the period is billable again."""
    period_id = _disputed_period(db, world)
    dispute = held_report.held(db, as_of="2026-02-20")["disputes"][0]
    decide_dispute(
        db,
        actor="supervisor",
        dispute_id=int(dispute["id"]),
        decision=DisputeStatus.UPHELD,
        decided_on="2026-01-25",
        waiver="5.00",
        note="half refunded",
    )
    assert held_report.held(db, as_of="2026-02-20")["disputes"] == []
    assert held_report.held(db, as_of="2026-02-20")["held_cents"] == 0
    assert period_id  # the period is still the one that was disputed


def test_the_held_report_can_keep_only_the_old_ones(db: Database, world: World) -> None:
    """``min_days`` is how a manager finds the disputes nobody is working on."""
    _disputed_period(db, world, opened_on="2026-01-21")
    assert held_report.held(db, as_of="2026-02-20", min_days=30)["disputes"] != []
    assert held_report.held(db, as_of="2026-02-20", min_days=31)["disputes"] == []
    assert held_report.held(db, as_of="2026-02-20", min_days=31)["held_cents"] == 0


def test_a_negative_min_days_is_refused(db: Database, world: World) -> None:
    """A threshold below zero would quietly mean nothing."""
    ship(db, world)
    with pytest.raises(DemurlyError) as caught:
        held_report.held(db, as_of="2026-02-20", min_days=-1)
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_the_held_report_answers_for_one_customer(db: Database, world: World) -> None:
    """A clerk chasing one account sees that account's frozen money alone."""
    _disputed_period(db, world)
    mine = held_report.held(db, as_of="2026-02-20", customer_code=world.customer.lower())
    assert mine["customer"] == world.customer
    assert mine["held_cents"] == 3000
    nobody = held_report.held(db, as_of="2026-02-20", customer_code="NOBODY")
    assert nobody["customers"] == []
    assert nobody["held_cents"] == 0
    assert nobody["customer"] == "NOBODY"


def test_the_held_command_reports_nothing_held_on_an_empty_desk(tmp_path, capsys) -> None:
    """The command answers, and an empty answer reads as zero rather than as silence."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "held", "--customer", "ACME"]) == 0
    out = capsys.readouterr().out
    assert "held\t0.00" in out
    assert "customer\tACME" in out


def test_the_held_command_refuses_a_negative_threshold(tmp_path, capsys) -> None:
    """A threshold below zero would quietly mean nothing."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "held", "--min-days", "-1"]) != 0
    assert "min_days" in capsys.readouterr().err


def test_a_dispute_opened_after_the_report_date_holds_nothing(db: Database, world: World) -> None:
    """Money cannot be frozen by a dispute that did not exist yet."""
    _disputed_period(db, world, opened_on="2026-01-21")
    assert held_report.held(db, as_of="2026-01-01")["held_cents"] == 0
    assert held_report.held(db, as_of="2026-01-20")["held_cents"] == 0
    assert held_report.held(db, as_of="2026-01-21")["held_cents"] == 3000


def test_the_held_export_writes_one_row_per_dispute(db: Database, world: World, tmp_path) -> None:
    """A manager sends the frozen list to a carrier, so it has to be a file."""
    import csv

    from demurly.domain.csv_export_desk import export_held

    _disputed_period(db, world)
    path = tmp_path / "held.csv"
    result = export_held(db, path=path, as_of="2026-02-20")
    assert result["rows"] == 1
    assert result["held"] == "30.00"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["customer"] == world.customer
    assert rows[0]["amount"] == "30.00"
    assert rows[0]["days_open"] == "30"


def test_the_held_export_honours_the_customer_and_the_threshold(
    db: Database, world: World, tmp_path
) -> None:
    """The same narrowing the report offers, or the file says something else."""
    from demurly.domain.csv_export_desk import export_held

    _disputed_period(db, world, opened_on="2026-01-21")
    assert (
        export_held(db, path=tmp_path / "a.csv", as_of="2026-02-20", customer_code="NOBODY")["rows"]
        == 0
    )
    assert export_held(db, path=tmp_path / "b.csv", as_of="2026-02-20", min_days=31)["rows"] == 0
    assert export_held(db, path=tmp_path / "c.csv", as_of="2026-02-20", min_days=30)["rows"] == 1


def test_the_held_report_buckets_the_money_by_how_long_it_waited(
    db: Database, world: World
) -> None:
    """A dispute past ninety days is a different problem from one opened last week."""
    _disputed_period(db, world, opened_on="2026-01-21")
    buckets = {row["bucket"]: row for row in held_report.held(db, as_of="2026-02-20")["buckets"]}
    assert list(buckets) == ["0-30", "31-60", "61-90", "90+"]
    assert buckets["0-30"]["disputes"] == 1
    assert buckets["0-30"]["amount"] == "30.00"
    assert buckets["90+"]["amount"] == "0.00"


def test_the_buckets_follow_the_money_into_the_oldest_one(db: Database, world: World) -> None:
    """The same dispute, read a quarter later, belongs in the 90+ bucket."""
    _disputed_period(db, world, opened_on="2026-01-21")
    buckets = {row["bucket"]: row for row in held_report.held(db, as_of="2026-05-30")["buckets"]}
    assert buckets["0-30"]["disputes"] == 0
    assert buckets["90+"]["disputes"] == 1
    assert buckets["90+"]["amount"] == "30.00"
    assert held_report.held(db, as_of="2026-05-30")["held"] == "30.00"


def test_a_dispute_on_a_void_period_holds_nothing(db: Database, world: World) -> None:
    """A voided period is not owed, so nothing on it can be frozen.

    The desk refuses to void a disputed period, so this can only arrive through a
    restored backup or a hand-edited ledger; the report still has to be right.
    """
    from demurly.specs.enums import PeriodStatus
    from demurly.store import periods

    period_id = _disputed_period(db, world)
    with db.transaction() as conn:
        periods.set_period_status(conn, period_id, PeriodStatus.VOID)
    assert held_report.held(db, as_of="2026-02-20")["held_cents"] == 0
    assert held_report.held(db, as_of="2026-02-20")["disputes"] == []


def test_the_held_report_says_which_charge_kind_is_frozen(db: Database, world: World) -> None:
    """Demurrage and detention are argued separately, so the money is split."""
    _disputed_period(db, world, opened_on="2026-01-21")
    kinds = {row["charge_kind"]: row for row in held_report.held(db, as_of="2026-02-20")["kinds"]}
    assert list(kinds) == [ChargeKind.DEMURRAGE.value]
    assert kinds[ChargeKind.DEMURRAGE.value]["disputes"] == 1
    assert kinds[ChargeKind.DEMURRAGE.value]["amount"] == "30.00"


def test_the_held_report_can_keep_only_the_big_ones(db: Database, world: World) -> None:
    """A manager reading the list wants the money that matters, not every dispute."""
    _disputed_period(db, world, opened_on="2026-01-21")
    assert held_report.held(db, as_of="2026-02-20", min_amount_cents=3000)["held_cents"] == 3000
    small = held_report.held(db, as_of="2026-02-20", min_amount_cents=3001)
    assert small["disputes"] == []
    assert small["held_cents"] == 0
    assert small["min_amount"] == "30.01"


def test_a_negative_min_amount_is_refused(db: Database, world: World) -> None:
    """A threshold below zero would quietly mean nothing."""
    ship(db, world)
    with pytest.raises(DemurlyError) as caught:
        held_report.held(db, as_of="2026-02-20", min_amount_cents=-1)
    assert caught.value.code is ErrorCode.INVALID_VALUE
    assert caught.value.field == "min_amount"


def test_the_held_command_takes_the_amount_threshold(tmp_path, capsys) -> None:
    """The flag reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "held", "--min-amount", "50.00"]) == 0
    assert "held\t0.00" in capsys.readouterr().out
    assert main(["--db", str(db), "report", "held", "--min-amount", "not-money"]) != 0


def test_the_dispute_export_carries_the_frozen_amount(db: Database, world: World, tmp_path) -> None:
    """The file a desk works from says what each dispute is worth."""
    import csv

    from demurly.domain.csv_export_desk import export_disputes

    _disputed_period(db, world, opened_on="2026-01-21")
    path = tmp_path / "disputes.csv"
    result = export_disputes(db, path=path, as_of="2026-02-20")
    assert result["rows"] == 1
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["customer"] == world.customer
    assert rows[0]["amount"] == "30.00"
    assert rows[0]["days_open"] == "30"
    assert rows[0]["respond_by"] == ""


def test_the_disputes_export_command_writes_a_file(tmp_path, capsys) -> None:
    """The parser carries the file path through to the written CSV."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    out = tmp_path / "disputes.csv"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db),
                "export",
                "disputes",
                "--as-of",
                "2026-02-20",
                "--file",
                str(out),
            ]
        )
        == 0
    )
    assert out.exists()
    assert "rows\t0" in capsys.readouterr().out


def test_the_held_report_can_start_from_a_date(db: Database, world: World) -> None:
    """A month's frozen money is what was frozen since the month started."""
    _disputed_period(db, world, opened_on="2026-01-21")
    assert held_report.held(db, as_of="2026-02-20", since="2026-01-01")["held_cents"] == 3000
    later = held_report.held(db, as_of="2026-02-20", since="2026-02-01")
    assert later["disputes"] == []
    assert later["since"] == "2026-02-01"


def test_the_held_command_takes_the_since_date(tmp_path, capsys) -> None:
    """The window reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "held", "--since", "2026-01-01"]) == 0
    assert "held\t0.00" in capsys.readouterr().out


def test_the_held_report_can_list_only_the_largest(db: Database, world: World) -> None:
    """A manager's page is the biggest frozen money, not every line."""
    _disputed_period(db, world, opened_on="2026-01-21")
    full = held_report.held(db, as_of="2026-02-20")
    assert len(full["disputes"]) == 1
    assert held_report.held(db, as_of="2026-02-20", top=1)["disputes"] == full["disputes"]
    assert held_report.held(db, as_of="2026-02-20", top=0)["disputes"] == []
    assert held_report.held(db, as_of="2026-02-20", top=0)["top"] == 0


def test_the_held_command_takes_the_top_flag(tmp_path, capsys) -> None:
    """The cap reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "held", "--top", "5"]) == 0
    assert "held\t0.00" in capsys.readouterr().out
