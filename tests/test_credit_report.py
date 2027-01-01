"""Money sitting on account: whose it is, when it arrived, and how long it waited."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.credit_reporting import exposure, unapplied_credits
from demurly.domain.invoices import create_invoice
from demurly.domain.payments import record_payment
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, PaymentMethod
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
    outcome = create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-20")
    return outcome.invoice


def test_a_receipt_nobody_applied_is_reported_with_its_age(db: Database, world: World) -> None:
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-05",
        amount="100.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="DEP-1",
        allow_credit=True,
    )
    payload = unapplied_credits(db, as_of="2026-01-15")
    assert payload["total"] == "100.00"
    assert payload["credits"][0]["reference"] == "DEP-1"
    assert payload["credits"][0]["days_held"] == 10


def test_an_applied_receipt_leaves_the_report(db: Database, world: World) -> None:
    invoice = _invoice(db, world)
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-05",
        amount="30.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="DEP-1",
        invoice_number=invoice["number"],
    )
    early = unapplied_credits(db, as_of="2026-01-15")
    assert early["total"] == "30.00"
    assert early["credits"][0]["remaining"] == "30.00"
    payload = unapplied_credits(db, as_of="2026-01-20")
    assert payload["credits"] == []
    assert payload["total"] == "0.00"


def test_the_ageing_puts_each_receipt_in_its_own_bucket(db: Database, world: World) -> None:
    for received, reference in (("2026-01-10", "NEW"), ("2025-11-01", "OLD")):
        record_payment(
            db,
            actor="cashier",
            customer_code=world.customer,
            received_on=received,
            amount="50.00",
            method=PaymentMethod.BANK_TRANSFER,
            reference=reference,
            allow_credit=True,
        )
    payload = unapplied_credits(db, as_of="2026-01-20")
    buckets = {row["bucket"]: row for row in payload["ageing"]}
    assert buckets["0-30"]["amount"] == "50.00"
    assert buckets["61-90"]["amount"] == "50.00"
    assert buckets["31-60"]["amount"] == "0.00"
    assert sum(int(row["amount_cents"]) for row in payload["ageing"]) == 10000


def test_the_customer_line_names_who_holds_the_oldest_money(db: Database, world: World) -> None:
    for received, amount in (("2026-01-10", "20.00"), ("2025-10-01", "30.00")):
        record_payment(
            db,
            actor="cashier",
            customer_code=world.customer,
            received_on=received,
            amount=amount,
            method=PaymentMethod.BANK_TRANSFER,
            reference=f"DEP-{received}",
            allow_credit=True,
        )
    payload = unapplied_credits(db, as_of="2026-01-20")
    row = payload["customers"][0]
    assert row["customer"] == world.customer
    assert row["credits"] == 2
    assert row["amount"] == "50.00"
    assert row["oldest_days"] == 111


def test_the_report_can_be_asked_about_one_customer(db: Database, world: World) -> None:
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-10",
        amount="25.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="DEP-ONE",
        allow_credit=True,
    )
    mine = unapplied_credits(db, as_of="2026-01-20", customer_code=world.customer.lower())
    assert mine["customer"] == world.customer
    assert mine["total"] == "25.00"
    other = unapplied_credits(db, as_of="2026-01-20", customer_code="NOBODY")
    assert other["credits"] == []


def test_the_floor_leaves_out_money_that_arrived_recently(db: Database, world: World) -> None:
    for received, reference in (("2026-01-15", "FRESH"), ("2025-11-01", "STALE")):
        record_payment(
            db,
            actor="cashier",
            customer_code=world.customer,
            received_on=received,
            amount="10.00",
            method=PaymentMethod.BANK_TRANSFER,
            reference=reference,
            allow_credit=True,
        )
    held = unapplied_credits(db, as_of="2026-01-20", min_days=60)
    assert [row["reference"] for row in held["credits"]] == ["STALE"]
    assert held["min_days"] == 60
    assert held["total"] == "10.00"


def test_the_command_accepts_the_two_filters(tmp_path, capsys) -> None:
    """The flags reach the report through the real parser, not only the domain."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db),
                "report",
                "credits",
                "--as-of",
                "2026-01-20",
                "--customer",
                "ACME",
                "--min-days",
                "60",
            ]
        )
        == 0
    )
    printed = capsys.readouterr().out
    assert "bucket" in printed
    assert "total" in printed


def test_the_unapplied_list_shows_only_receipts_with_money_left(db: Database, world: World) -> None:
    from demurly.store import receipts as receipts_store

    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-05",
        amount="70.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="HOLD",
        allow_credit=True,
    )
    rows = receipts_store.list_payments(db.connection, unapplied_only=True)
    assert [row["reference"] for row in rows] == ["HOLD"]
    assert receipts_store.list_payments(db.connection, unapplied_only=False) != []


def test_the_statement_and_the_report_agree_on_the_held_money(db: Database, world: World) -> None:
    """Two ways to ask the same question must not answer differently."""
    from demurly.domain.statement import statement

    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-05",
        amount="55.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="AGREE",
        allow_credit=True,
    )
    report = unapplied_credits(db, as_of="2026-01-20", customer_code=world.customer)
    account = statement(db, customer_code=world.customer, as_of="2026-01-20")
    assert report["total_cents"] == account["credit_cents"] == 5500


def test_the_statement_shows_the_money_a_dispute_is_holding(db: Database, world: World) -> None:
    """A frozen period is neither owed nor paid, so the statement has to name it."""
    from demurly.domain.disputes import open_dispute
    from demurly.domain.statement import statement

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
        opened_on="2026-01-21",
        reason="the free days were counted from the wrong move",
    )
    payload = statement(db, customer_code=world.customer, as_of="2026-02-20")
    assert payload["disputed"] == "30.00"
    assert payload["disputed_cents"] == 3000
    assert payload["disputed_periods"] == 1


def test_a_statement_without_disputes_says_so_with_a_zero(db: Database, world: World) -> None:
    """Zero rather than a missing key: a reader must not guess."""
    from demurly.domain.statement import statement

    ship(db, world)
    payload = statement(db, customer_code=world.customer, as_of="2026-02-20")
    assert payload["disputed"] == "0.00"
    assert payload["disputed_periods"] == 0


def test_the_credit_report_can_keep_only_the_big_ones(db: Database, world: World) -> None:
    """A clerk hunting real money should not read a page of small credits."""
    from demurly.domain.credit_reporting import unapplied_credits

    ship(db, world)
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-02",
        amount="25.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="DEP-2",
        allow_credit=True,
    )
    assert unapplied_credits(db, as_of="2026-01-10")["credits"] != []
    assert unapplied_credits(db, as_of="2026-01-10", min_amount_cents=2500)["credits"] != []
    assert unapplied_credits(db, as_of="2026-01-10", min_amount_cents=2501)["credits"] == []


def test_the_credits_command_takes_the_amount_threshold(tmp_path, capsys) -> None:
    """The threshold reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "credits", "--min-amount", "100.00"]) == 0
    out = capsys.readouterr().out
    assert "total\t0.00" in out
    assert "90+\t0\t0.00" in out


def test_the_payment_list_can_keep_only_the_big_receipts(tmp_path, capsys) -> None:
    """A cashier hunting real money should not read a page of small receipts."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "payment", "list", "--min-amount", "100.00"]) == 0
    assert capsys.readouterr().out.strip() == "[]"


def test_the_statement_carries_the_customers_own_ageing(db: Database, world: World) -> None:
    """A statement should answer "how late am I" without the book's ageing report."""
    from demurly.domain.statement import statement

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    payload = statement(db, customer_code=world.customer, as_of="2026-03-10")
    buckets = {row["bucket"]: row["amount"] for row in payload["ageing"]}
    assert list(buckets) == ["current", "0-30", "31-60", "61-90", "90+"]
    assert buckets["0-30"] == "30.00"
    assert buckets["current"] == "0.00"


def test_a_settled_statement_ages_to_nothing(db: Database, world: World) -> None:
    """Nothing owed means nothing in any band."""
    from demurly.domain.statement import statement

    ship(db, world)
    payload = statement(db, customer_code=world.customer, as_of="2026-03-10")
    assert {row["amount"] for row in payload["ageing"]} == {"0.00"}


def test_the_statement_provides_against_the_customers_own_ageing(
    db: Database, world: World
) -> None:
    """A customer asking for terms is asking about this number."""
    from demurly.domain.statement import statement

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    payload = statement(db, customer_code=world.customer, as_of="2026-03-10")
    assert payload["provision"] == "0.30"
    assert payload["provision_cents"] == 30
    assert statement(db, customer_code=world.customer, as_of="2026-06-30")["provision"] == "15.00"


def test_a_cheque_in_the_drawer_sits_beside_the_balance(db: Database, world: World) -> None:
    """Paper the desk can present is not money, but it is not exposure either."""
    from conftest import ship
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
        due_on="2026-03-01",
        amount="20.00",
        reference="CHQ-9001",
    )
    row = exposure(db, customer_code=world.customer)["customers"][0]
    assert row["outstanding"] == "30.00"
    assert row["cheques"] == "20.00"
    assert row["cheques_held"] == 1
    assert row["expected"] == "10.00"


def test_a_cleared_cheque_stops_counting_as_paper(db: Database, world: World) -> None:
    """Once it cleared, the money is in the ledger and the drawer is empty."""
    from conftest import ship
    from demurly.domain.cheques import clear_cheque, register_cheque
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
    cheque = register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        due_on="2026-03-01",
        amount="30.00",
        reference="CHQ-9002",
    )
    clear_cheque(db, actor="cashier", cheque_id=cheque["id"], cleared_on="2026-03-02")
    row = exposure(db, customer_code=world.customer)["customers"][0]
    assert row["cheques_cents"] == 0
    assert row["outstanding"] == "0.00"
    assert row["expected"] == "0.00"


def test_a_plan_sits_beside_the_balance_in_the_exposure_report(db: Database, world: World) -> None:
    """The desk's own promise to take the money later is not exposure either."""
    from conftest import ship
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
        first_due="2026-03-01",
    )
    row = exposure(db, customer_code=world.customer)["customers"][0]
    assert row["planned"] == "30.00"
    assert row["planned_parts"] == 2
    assert row["expected"] == "0.00"


def test_the_held_money_is_read_by_how_it_arrived(db: Database, world: World) -> None:
    """A transfer left unapplied is an allocation somebody forgot, not a lost cheque."""
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-05",
        amount="100.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="DEP-2",
        allow_credit=True,
    )
    payload = unapplied_credits(db, as_of="2026-01-15")
    method = payload["by_method"][0]
    assert method["method"] == "bank_transfer"
    assert method["amount_cents"] == payload["total_cents"]
    assert method["oldest_days"] == 10
    assert main(["--db", str(db.path), "report", "credits", "--by-method"]) == 0
