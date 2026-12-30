"""Money held on account: a deposit, and applying it to a later invoice."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain import credit_reporting
from demurly.domain.credits import apply_credit
from demurly.domain.invoices import create_invoice, invoice_view
from demurly.domain.money import format_cents
from demurly.domain.payments import record_payment, reverse_payment
from demurly.domain.period_admin import compute_period
from demurly.domain.statement import statement as customer_statement
from demurly.specs.enums import ChargeKind, PaymentMethod
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import receipts
from demurly.store.db import Database


def _bill(db: Database, world: World, issued_on: str = "2026-01-24") -> dict:
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on=issued_on
    ).invoice


def _deposit(db: Database, world: World, amount: str, *, customer: str | None = None) -> dict:
    return record_payment(
        db,
        actor="cashier",
        customer_code=customer or world.customer,
        received_on="2026-02-01",
        amount=amount,
        method=PaymentMethod.BANK_TRANSFER,
        reference="TR-1",
        allow_credit=True,
    )


def test_a_deposit_beyond_the_balance_is_refused_by_default(db: Database, world: World) -> None:
    ship(db, world)
    _bill(db, world)
    with pytest.raises(DemurlyError) as caught:
        record_payment(
            db,
            actor="cashier",
            customer_code=world.customer,
            received_on="2026-02-01",
            amount="50.00",
            method=PaymentMethod.BANK_TRANSFER,
            reference="TR-1",
        )
    assert caught.value.code is ErrorCode.INVOICE_OVERPAID


def test_a_deposit_beyond_the_balance_is_held_when_allowed(db: Database, world: World) -> None:
    ship(db, world)
    _bill(db, world)
    result = _deposit(db, world, "50.00")
    assert result["unallocated_cents"] == 2000
    assert result["credit_balance_cents"] == 2000
    statement = customer_statement(db, customer_code=world.customer, as_of="2026-03-01")
    assert statement["outstanding_cents"] == 0


def test_held_credit_settles_a_later_invoice(db: Database, world: World) -> None:
    ship(db, world)
    _deposit(db, world, "50.00")
    invoice = _bill(db, world, issued_on="2026-02-20")
    result = apply_credit(
        db, actor="cashier", payment_id=1, invoice_number=invoice["number"], amount="20.00"
    )
    assert result["applied_cents"] == 2000
    assert result["left_cents"] == 3000
    view = invoice_view(db, invoice["number"])
    assert view["paid_cents"] == 2000
    assert view["invoice"]["status"] == "partially_paid"
    assert receipts.credit_balance_cents(db.connection, int(view["invoice"]["customer_id"])) == 3000


def test_credit_beyond_what_is_held_is_refused(db: Database, world: World) -> None:
    ship(db, world)
    _deposit(db, world, "40.00")
    invoice = _bill(db, world, issued_on="2026-02-20")
    with pytest.raises(DemurlyError) as caught:
        apply_credit(
            db, actor="cashier", payment_id=1, invoice_number=invoice["number"], amount="45.00"
        )
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_a_reversed_receipt_holds_no_credit(db: Database, world: World) -> None:
    ship(db, world)
    _deposit(db, world, "40.00")
    reverse_payment(db, actor="cashier", payment_id=1, reversed_on="2026-02-05", reason="returned")
    invoice = _bill(db, world, issued_on="2026-02-20")
    with pytest.raises(DemurlyError) as caught:
        apply_credit(db, actor="cashier", payment_id=1, invoice_number=invoice["number"])
    assert caught.value.code is ErrorCode.PAYMENT_STATE


def test_credit_cannot_be_applied_to_another_customers_invoice(db: Database, world: World) -> None:
    from demurly.domain.registry import register_customer

    ship(db, world)
    register_customer(db, actor="setup", code="OTHER", name="Other Trading")
    _deposit(db, world, "40.00", customer="OTHER")
    invoice = _bill(db, world, issued_on="2026-02-20")
    with pytest.raises(DemurlyError) as caught:
        apply_credit(db, actor="cashier", payment_id=1, invoice_number=invoice["number"])
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_the_credit_balance_shows_in_the_exposure_report(db: Database, world: World) -> None:
    ship(db, world)
    _deposit(db, world, "50.00")
    _bill(db, world, issued_on="2026-02-20")
    payload = credit_reporting.exposure(db)
    row = next(item for item in payload["customers"] if item["customer"] == world.customer)
    assert row["outstanding"] == "30.00"
    assert format_cents(row["credit_cents"]) == "50.00"


def test_credit_without_a_named_invoice_lands_on_the_oldest_open_one(
    db: Database, world: World
) -> None:
    """A deposit taken before the invoice existed lands on it without being named."""
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-10",
        amount="100.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="DEP-EARLY",
        allow_credit=True,
    )
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    first = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    result = apply_credit(db, actor="cashier", payment_id=1)
    assert result["invoice"]["number"] == first.invoice["number"]
    assert result["applied_cents"] > 0


def test_a_deposit_with_nothing_open_says_so(db: Database, world: World) -> None:
    """The refusal names the payment, because the clerk needs the number to act."""
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-10",
        amount="20.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="DEP-LONELY",
        allow_credit=True,
    )
    with pytest.raises(DemurlyError) as refused:
        apply_credit(db, actor="cashier", payment_id=1)
    assert refused.value.code is ErrorCode.INVOICE_STATE
    assert "payment #1 has no open invoice" in str(refused.value)


def test_the_command_applies_credit_without_naming_an_invoice(tmp_path, capsys) -> None:
    """The flag is optional through the real parser, not only in the domain."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    code = main(["--db", str(db), "payment", "apply", "--id", "1", "--actor", "cashier"])
    printed = capsys.readouterr()
    # The flags are accepted without an invoice; the ledger refuses the missing payment.
    assert code == 2
    assert "payment" in printed.err.lower() or "payment" in printed.out.lower()


def test_the_exposure_report_answers_for_one_customer(db: Database, world: World) -> None:
    """A controller checking one account should not have to read the whole book."""
    from demurly.domain.credit_reporting import exposure

    ship(db, world)
    mine = exposure(db, customer_code=world.customer.lower())
    assert mine["customer"] == world.customer
    assert [row["customer"] for row in mine["customers"]] == [world.customer]
    nobody = exposure(db, customer_code="NOBODY")
    assert nobody["customers"] == []
    assert nobody["over_limit"] == []


def test_the_exposure_command_takes_the_customer_flag(tmp_path, capsys) -> None:
    """The flag reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "exposure", "--customer", "ACME"]) == 0
    assert "customer\tACME" in capsys.readouterr().out


def test_the_exposure_report_weighs_the_promises_against_the_balance(
    db: Database, world: World
) -> None:
    """A promise is the difference between what is owed and what is expected."""
    from demurly.domain.credit_reporting import exposure
    from demurly.domain.invoices import create_invoice
    from demurly.domain.period_admin import compute_period
    from demurly.domain.promises import promise_payment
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
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-10",
        amount="10.00",
    )
    row = exposure(db)["customers"][0]
    assert row["outstanding"] == "30.00"
    assert row["promised"] == "10.00"
    assert row["expected"] == "20.00"
    assert row["expected_cents"] == 2000


def test_the_statement_text_names_the_allowance(tmp_path, capsys) -> None:
    """The figure belongs on the page, not only in the JSON."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    assert (
        main(
            [
                "--db",
                str(db),
                "customer",
                "add",
                "--code",
                "ACME",
                "--name",
                "Acme",
                "--actor",
                "setup",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["--db", str(db), "statement", "--customer", "ACME"]) == 0
    out = capsys.readouterr().out
    assert "provision\t0.00" in out
    assert "bucket\tamount" in out
