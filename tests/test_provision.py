"""The bad-debt provision: what the ageing says the book will not collect."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.provision import DEFAULT_RATES, parse_rates, provision
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _bill(db: Database, world: World, *, issued_on: str = "2026-01-24") -> dict:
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


def test_a_fresh_invoice_carries_the_smallest_rate(db: Database, world: World) -> None:
    """A week late is a nudge, not a loss, so it is provided at one per cent."""
    _bill(db, world)
    payload = provision(db, as_of="2026-02-01")
    bucket = next(row for row in payload["buckets"] if row["bucket"] == "0-30")
    assert bucket["balance"] == "30.00"
    assert bucket["rate_pct"] == 1.0
    assert bucket["provision"] == "0.30"
    assert payload["provision"] == "0.30"


def test_a_badly_late_invoice_carries_the_largest_rate(db: Database, world: World) -> None:
    """Money nobody has seen for a quarter is provided at half."""
    _bill(db, world)
    payload = provision(db, as_of="2026-06-30")
    bucket = next(row for row in payload["buckets"] if row["bucket"] == "90+")
    assert bucket["invoices"] == 1
    assert bucket["rate_pct"] == 50.0
    assert bucket["provision"] == "15.00"


def test_the_rates_can_be_set_for_the_month(db: Database, world: World) -> None:
    """An auditor's percentages are not the desk's, so they are an argument."""
    _bill(db, world)
    payload = provision(db, as_of="2026-02-01", rates=(0.0, 0.0, 0.0, 0.0))
    assert payload["provision"] == "0.00"
    assert payload["buckets"][0]["balance"] == "30.00"


def test_a_rate_outside_the_range_is_refused(db: Database, world: World) -> None:
    """A hundred and twenty per cent of a balance is not a provision."""
    ship(db, world)
    with pytest.raises(DemurlyError) as caught:
        provision(db, as_of="2026-02-01", rates=(0.0, 0.0, 0.0, 120.0))
    assert caught.value.code is ErrorCode.INVALID_VALUE
    assert caught.value.field == "rates"


def test_the_wrong_number_of_rates_is_refused(db: Database, world: World) -> None:
    """One rate per bucket, or the figure is not comparable."""
    ship(db, world)
    with pytest.raises(DemurlyError) as caught:
        provision(db, as_of="2026-02-01", rates=(1.0, 5.0))
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_the_rates_flag_is_read_from_one_string() -> None:
    """The command line carries four numbers, so the parsing is its own rule."""
    assert parse_rates("1,5,20,50") == DEFAULT_RATES
    assert parse_rates(" 0 , 2.5 ,10, 40 ") == (0.0, 2.5, 10.0, 40.0)
    with pytest.raises(DemurlyError):
        parse_rates("1,5,20")
    with pytest.raises(DemurlyError):
        parse_rates("1,5,twenty,50")


def test_the_provision_can_be_asked_for_one_customer(db: Database, world: World) -> None:
    """A controller asking about one account should not read the whole book."""
    _bill(db, world)
    mine = provision(db, as_of="2026-02-01", customer_code=world.customer.lower())
    assert mine["customer"] == world.customer
    assert [row["customer"] for row in mine["customers"]] == [world.customer]
    nobody = provision(db, as_of="2026-02-01", customer_code="NOBODY")
    assert nobody["buckets"][0]["balance"] == "0.00"
    assert nobody["provision"] == "0.00"


def test_paid_money_is_not_provided_against(db: Database, world: World) -> None:
    """A settled invoice is not a doubtful debt."""
    from demurly.domain.payments import record_payment
    from demurly.specs.enums import PaymentMethod

    invoice = _bill(db, world)
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-30",
        amount="30.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-7",
        invoice_number=invoice["number"],
    )
    payload = provision(db, as_of="2026-02-01")
    assert payload["balance"] == "0.00"
    assert payload["provision"] == "0.00"


def test_the_allowance_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """The year-end file needs the allowance, bucket by bucket."""
    import csv

    from demurly.domain.csv_export import export_provision

    _bill(db, world)
    path = tmp_path / "provision.csv"
    result = export_provision(db, path=path, as_of="2026-02-01")
    assert result["rows"] == 4
    assert result["provision"] == "0.30"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["bucket"] == "0-30"
    assert rows[0]["balance"] == "30.00"
    assert rows[0]["provision"] == "0.30"


def test_the_report_and_the_export_run_from_the_parser(tmp_path, capsys) -> None:
    """Both commands answer through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    out = tmp_path / "provision.csv"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "provision", "--rates", "0,0,0,0"]) == 0
    assert "provision\t0.00" in capsys.readouterr().out
    assert main(["--db", str(db), "report", "provision", "--rates", "1,2,3"]) != 0
    assert (
        main(["--db", str(db), "export", "provision", "--as-of", "2026-02-01", "--file", str(out)])
        == 0
    )
    assert out.exists()
    assert "rows\t4" in capsys.readouterr().out


def test_the_provision_can_keep_only_the_big_balances(db: Database, world: World) -> None:
    """An allowance over balances nobody is chasing is noise."""
    _bill(db, world)
    assert provision(db, as_of="2026-02-01", min_amount_cents=3000)["provision"] == "0.30"
    small = provision(db, as_of="2026-02-01", min_amount_cents=3001)
    assert small["provision"] == "0.00"
    assert small["min_amount"] == "30.01"


def test_the_allowance_is_read_per_trade(db: Database, world: World) -> None:
    """Finance wants to know which kind of work the allowance sits against."""
    _bill(db, world)
    payload = provision(db, as_of="2026-06-10")
    assert payload["by_segment"], "the segment rollup should carry the allowance"
    assert payload["by_segment"][0]["provision_cents"] == payload["provision_cents"]
    assert main(["--db", str(db.path), "report", "provision", "--by-segment"]) == 0
