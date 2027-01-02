"""Ageing bands built from the boundaries a desk actually chases at."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain import receivables
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.provision import provision
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def test_the_default_bands_are_the_familiar_four() -> None:
    bands = receivables.ageing_buckets()
    assert [name for name, _, _ in bands] == ["1-30", "31-60", "61-90", "90+"]


def test_custom_boundaries_build_matching_labels() -> None:
    bands = receivables.ageing_buckets((15, 45))
    assert [name for name, _, _ in bands] == ["1-15", "16-45", "45+"]


@pytest.mark.parametrize("bad", [(0,), (-5,), (60, 30), (30, 30), ()])
def test_unusable_boundaries_are_refused(bad: tuple[int, ...]) -> None:
    with pytest.raises(DemurlyError) as caught:
        receivables.ageing_buckets(bad)
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_a_custom_band_takes_the_money_that_falls_in_it(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    payload = receivables.ageing(db, as_of="2026-03-01", boundaries=(15, 45))
    row = payload["customers"][0]
    assert payload["buckets"] == ["current", "1-15", "16-45", "45+"]
    assert row["1-15"] == "30.00"
    assert row["16-45"] == "0.00"


def test_the_bands_are_reported_so_a_reader_knows_what_it_read(db: Database, world: World) -> None:
    payload = receivables.ageing(db, as_of="2026-02-01")
    assert payload["buckets"] == ["current", "1-30", "31-60", "61-90", "90+"]
    assert payload["customers"] == []


def test_the_ageing_can_answer_for_one_customer(db: Database, world: World) -> None:
    """A controller chasing one account should not read the whole book."""
    from money_helpers import bill

    ship(db, world)
    bill(db, world)
    mine = receivables.ageing(db, as_of="2026-03-01", customer_code=world.customer.lower())
    assert [row["customer_code"] for row in mine["customers"]] == [world.customer]
    nobody = receivables.ageing(db, as_of="2026-03-01", customer_code="NOBODY")
    assert nobody["customers"] == []


def test_the_command_takes_the_customer_flag(tmp_path, capsys) -> None:
    """The flag reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "ageing", "--customer", "ACME"]) == 0
    assert "customer_code" in capsys.readouterr().out


def test_the_filtered_ageing_keeps_the_buckets_and_the_total(db: Database, world: World) -> None:
    """Filtering narrows the rows, not the shape of the report."""
    from money_helpers import bill

    ship(db, world)
    bill(db, world)
    whole = receivables.ageing(db, as_of="2026-03-01")
    mine = receivables.ageing(db, as_of="2026-03-01", customer_code=world.customer)
    assert mine["buckets"] == whole["buckets"]
    assert sum(int(row["total_cents"]) for row in mine["customers"]) == sum(
        int(row["total_cents"]) for row in whole["customers"]
    )


def test_the_unbilled_report_answers_for_one_customer(db: Database, world: World) -> None:
    """The same filter the ageing takes, on the report a customer asks about."""
    from money_helpers import bill

    ship(db, world)
    bill(db, world)
    mine = receivables.unbilled(db, customer_code=world.customer.lower())
    assert mine["customer"] == world.customer
    assert [row["customer_code"] for row in mine["customers"]] == [world.customer]
    assert receivables.unbilled(db, customer_code="NOBODY")["customers"] == []


def test_the_unbilled_command_takes_the_customer_flag(tmp_path, capsys) -> None:
    """The flag reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "unbilled", "--customer", "ACME"]) == 0
    assert "customer_code" in capsys.readouterr().out


def test_the_overdue_report_answers_for_one_customer(db: Database, world: World) -> None:
    """The list a controller reads before a call, narrowed to that customer."""
    from demurly.domain.exposure import overdue
    from money_helpers import bill

    ship(db, world)
    bill(db, world)
    mine = overdue(db, as_of="2026-03-01", customer_code=world.customer.lower())
    assert mine["customer"] == world.customer
    assert [row["customer_code"] for row in mine["invoices"]] == [world.customer]
    assert overdue(db, as_of="2026-03-01", customer_code="NOBODY")["invoices"] == []


def test_the_overdue_command_takes_the_customer_flag(tmp_path, capsys) -> None:
    """The flag reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "overdue", "--customer", "ACME"]) == 0
    assert "outstanding" in capsys.readouterr().out


def test_the_time_bar_answers_for_one_customer(db: Database, world: World) -> None:
    """The claim window a clerk watches, narrowed to the account in front of them."""
    from money_helpers import bill

    ship(db, world)
    bill(db, world)
    mine = receivables.time_bar(db, as_of="2026-03-01", customer_code=world.customer.lower())
    assert mine["customer"] == world.customer
    assert {row["customer"] for row in mine["open"] + mine["barred"]} <= {world.customer}
    nobody = receivables.time_bar(db, as_of="2026-03-01", customer_code="NOBODY")
    assert nobody["open"] == []
    assert nobody["barred"] == []


def test_the_time_bar_command_takes_the_customer_flag(tmp_path, capsys) -> None:
    """The flag reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "time-bar", "--customer", "ACME"]) == 0
    assert "closing_soon" in capsys.readouterr().out


def test_the_overdue_report_can_keep_only_the_old_ones(db: Database, world: World) -> None:
    """A desk escalates what is badly late; the rest is a dunning run, not a call."""
    from demurly.domain.exposure import overdue

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    whole = overdue(db, as_of="2026-03-01")
    assert whole["invoices"] != []
    late = int(whole["invoices"][0]["days_late"])
    assert overdue(db, as_of="2026-03-01", min_days=late)["invoices"] != []
    assert overdue(db, as_of="2026-03-01", min_days=late + 1)["invoices"] == []
    assert overdue(db, as_of="2026-03-01", min_days=late + 1)["min_days"] == late + 1


def test_the_overdue_command_takes_the_min_days_flag(tmp_path, capsys) -> None:
    """The flag reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "overdue", "--min-days", "90"]) == 0
    assert "outstanding\t0.00" in capsys.readouterr().out


def test_the_unbilled_report_can_keep_only_the_big_accounts(db: Database, world: World) -> None:
    """A month-end run starts with the accounts worth an invoice."""
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    whole = receivables.unbilled(db)
    assert whole["customers"] != []
    assert receivables.unbilled(db, min_amount_cents=3000)["customers"] != []
    assert receivables.unbilled(db, min_amount_cents=3001)["customers"] == []
    assert receivables.unbilled(db, min_amount_cents=3001)["min_amount"] == "30.01"


def test_the_unbilled_command_takes_the_amount_threshold(tmp_path, capsys) -> None:
    """The threshold reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "unbilled", "--min-amount", "500.00"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "report", "unbilled"]) == 0
    assert '"min_amount": "0.00"' in capsys.readouterr().out


def test_the_overdue_report_can_keep_only_the_big_balances(db: Database, world: World) -> None:
    """A dunning call is about the money, so the small balances can drop out."""
    from demurly.domain.exposure import overdue

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    assert overdue(db, as_of="2026-03-01", min_amount_cents=3000)["invoices"] != []
    assert overdue(db, as_of="2026-03-01", min_amount_cents=3001)["invoices"] == []
    assert overdue(db, as_of="2026-03-01", min_amount_cents=3001)["min_amount"] == "30.01"


def test_the_time_bar_can_list_the_windows_closing_this_week(db: Database, world: World) -> None:
    """A claim window that shuts next week is the deadline the desk works to."""
    from demurly.domain.registry import update_customer_terms

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    update_customer_terms(db, actor="setup", code=world.customer, claim_window_days=30)
    tight = receivables.time_bar(db, as_of="2026-02-10", closing_within=0)
    assert tight["closing_within"] == 0
    assert tight["closing_soon"] == []
    soon = receivables.time_bar(db, as_of="2026-02-10", closing_within=1)
    assert [item["days_left"] for item in soon["closing_soon"]] == [1]
    wide = receivables.time_bar(db, as_of="2026-02-10", closing_within=60)
    assert wide["closing_soon"] != []
    assert receivables.time_bar(db, as_of="2026-02-10")["closing_within"] is None


def test_the_ageing_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """An accountant works the phone from the file, not the screen."""
    import csv

    from demurly.domain.csv_export import export_ageing

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    path = tmp_path / "ageing.csv"
    result = export_ageing(db, path=path, as_of="2026-03-01")
    assert result["rows"] == 1
    assert result["total"] == "30.00"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["customer_code"] == world.customer
    assert rows[0]["total"] == "30.00"


def test_the_ageing_export_runs_from_the_parser(tmp_path, capsys) -> None:
    """The export command answers through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    out = tmp_path / "ageing.csv"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert (
        main(["--db", str(db), "export", "ageing", "--as-of", "2026-03-01", "--file", str(out)])
        == 0
    )
    assert out.exists()
    assert "rows\t0" in capsys.readouterr().out


def test_the_ageing_can_keep_only_the_big_accounts(db: Database, world: World) -> None:
    """A dunning run starts with the accounts worth a call."""
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    whole = receivables.ageing(db, as_of="2026-03-01")
    assert whole["customers"] != []
    assert receivables.ageing(db, as_of="2026-03-01", min_amount_cents=3000)["customers"] != []
    assert receivables.ageing(db, as_of="2026-03-01", min_amount_cents=3001)["customers"] == []
    assert (
        receivables.ageing(db, as_of="2026-03-01", min_amount_cents=3001)["min_amount"] == "30.01"
    )


def test_the_ageing_command_takes_the_amount_threshold(tmp_path, capsys) -> None:
    """The threshold reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "report", "ageing", "--min-amount", "50.00"]) == 0
    assert '"min_amount": "50.00"' in capsys.readouterr().out


def test_the_ageing_carries_the_allowance_the_buckets_support(db: Database, world: World) -> None:
    """The ageing says how late the money is; the allowance says what that is worth."""
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    payload = receivables.ageing(db, as_of="2026-03-01")
    overlay = payload["provision"]
    assert overlay["balance"] == "30.00"
    alone = provision(db, as_of="2026-03-01")
    assert overlay["buckets"] == alone["buckets"]
    assert [band["bucket"] for band in overlay["buckets"]][:1] == ["0-30"]
    assert overlay["provision"] == alone["provision"] == "0.30"


def test_a_thresholded_ageing_provisions_only_what_it_shows(db: Database, world: World) -> None:
    """An allowance computed over accounts the report left out would be a different figure."""
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    shown = receivables.ageing(db, as_of="2026-03-01", min_amount_cents=3001)
    assert shown["customers"] == []
    assert shown["provision"]["balance"] == "0.00"
    assert shown["provision"]["provision"] == "0.00"


def test_the_ageing_command_prints_the_allowance(tmp_path, capsys) -> None:
    """The number that follows from the buckets belongs on the same page."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "ageing"]) == 0
    assert "provision\t0.00" in capsys.readouterr().out
