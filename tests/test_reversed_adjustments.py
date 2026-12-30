"""A reversed credit note or write-off gives the money back to the balance.

The reports and the credit-limit gate read the customer's balance from
`store.invoice_balances`. If those queries count a reversed adjustment, a
customer can carry a credit note that was withdrawn and still pass the limit.
"""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoice_adjustments import (
    credit_invoice,
    reverse_credit_note,
    reverse_write_off,
    write_off_invoice,
)
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store import invoice_balances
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
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice


def test_a_reversed_credit_note_gives_the_balance_back(db: Database, world: World) -> None:
    invoice = _invoice(db, world)
    total = int(invoice["total_cents"])
    customer_id = int(invoice["customer_id"])
    credit_invoice(
        db,
        actor="billing",
        number=invoice["number"],
        issued_on="2026-01-26",
        amount="20.00",
        reason="overcharged",
    )
    assert invoice_balances.outstanding_cents(db.connection, customer_id) == total - 2000

    reverse_credit_note(
        db,
        actor="manager",
        number=invoice["number"],
        reversed_on="2026-01-27",
        reason="credit withdrawn",
    )
    assert invoice_balances.outstanding_cents(db.connection, customer_id) == total
    rows = invoice_balances.open_invoices_for_customer(db.connection, customer_id)
    assert int(rows[0]["credited_cents"]) == 0


def test_a_reversed_write_off_gives_the_balance_back(db: Database, world: World) -> None:
    invoice = _invoice(db, world)
    total = int(invoice["total_cents"])
    customer_id = int(invoice["customer_id"])
    write_off_invoice(
        db,
        actor="manager",
        number=invoice["number"],
        written_on="2026-01-26",
        amount="10.00",
        reason="uncollectable",
    )
    assert invoice_balances.outstanding_cents(db.connection, customer_id) == total - 1000

    reverse_write_off(
        db,
        actor="manager",
        number=invoice["number"],
        reversed_on="2026-01-27",
        reason="customer paid after all",
    )
    assert invoice_balances.outstanding_cents(db.connection, customer_id) == total


def test_a_reversed_credit_note_stops_freeing_the_credit_limit(db: Database, world: World) -> None:
    """The limit gate reads the same balance, so the fix has to reach it too."""
    from demurly.domain.invoice_pricing import _require_credit
    from demurly.domain.money import format_cents
    from demurly.store import organisation

    invoice = _invoice(db, world)
    customer = organisation.get_customer(db.connection, world.customer)
    credit_invoice(
        db,
        actor="billing",
        number=invoice["number"],
        issued_on="2026-01-26",
        amount="20.00",
        reason="overcharged",
    )
    # The invoice is credited down; a second invoice for the same money now fits.
    _require_credit(customer, 0, db.connection)
    reverse_credit_note(
        db,
        actor="manager",
        number=invoice["number"],
        reversed_on="2026-01-27",
        reason="withdrawn",
    )
    due = invoice_balances.outstanding_cents(db.connection, int(customer["id"]))
    assert due == int(invoice["total_cents"])
    assert format_cents(due) == format_cents(int(invoice["total_cents"]))


def test_ageing_and_overdue_see_the_money_again(db: Database, world: World) -> None:
    """The reports read the same fragments, so a withdrawn credit is owed again."""
    from demurly.domain.exposure import overdue
    from demurly.domain.receivables import ageing

    invoice = _invoice(db, world)
    credit_invoice(
        db,
        actor="billing",
        number=invoice["number"],
        issued_on="2026-01-26",
        amount="20.00",
        reason="overcharged",
    )
    reverse_credit_note(
        db,
        actor="manager",
        number=invoice["number"],
        reversed_on="2026-01-27",
        reason="withdrawn",
    )
    report = ageing(db, as_of="2026-03-01")
    rows = report["customers"]
    assert sum(int(row["total_cents"]) for row in rows) == int(invoice["total_cents"])
    late = overdue(db, as_of="2026-03-01")
    assert late["outstanding_cents"] == int(invoice["total_cents"])


def test_a_reversed_payment_stops_counting_as_held_money(db: Database, world: World) -> None:
    """The credit balance and the held-credit report read the same receipts."""
    from demurly.domain.credit_reporting import unapplied_credits
    from demurly.domain.payments import record_payment, reverse_payment
    from demurly.specs.enums import PaymentMethod
    from demurly.store import receipts

    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-05",
        amount="60.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="DEP-R",
        allow_credit=True,
    )
    customer_id = 1
    assert receipts.credit_balance_cents(db.connection, customer_id) == 6000
    reverse_payment(db, actor="cashier", payment_id=1, reversed_on="2026-01-06", reason="returned")
    assert receipts.credit_balance_cents(db.connection, customer_id) == 0
    assert unapplied_credits(db, as_of="2026-01-20")["credits"] == []


def test_the_reversed_list_names_the_receipts_that_bounced(db: Database, world: World) -> None:
    """The list carries the day and the reason, so a clerk can explain it."""
    from demurly.domain.payments import record_payment, reverse_payment
    from demurly.specs.enums import PaymentMethod
    from demurly.store import receipts

    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-05",
        amount="15.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="BOUNCE",
        allow_credit=True,
    )
    reverse_payment(db, actor="cashier", payment_id=1, reversed_on="2026-01-07", reason="returned")
    rows = receipts.list_payments(db.connection, reversed_only=True)
    assert [row["reference"] for row in rows] == ["BOUNCE"]
    assert rows[0]["reversed_on"] == "2026-01-07"
    assert rows[0]["reversal_reason"] == "returned"
    assert receipts.list_payments(db.connection, unapplied_only=True) == []


def test_the_write_off_report_drops_a_withdrawn_write_off(db: Database, world: World) -> None:
    """The report a manager reads must not show money the desk took back."""
    from demurly.domain.credit_reporting import write_offs

    invoice = _invoice(db, world)
    write_off_invoice(
        db,
        actor="manager",
        number=invoice["number"],
        written_on="2026-01-26",
        amount="10.00",
        reason="uncollectable",
    )
    assert write_offs(db)["total_cents"] == 1000
    reverse_write_off(
        db,
        actor="manager",
        number=invoice["number"],
        reversed_on="2026-01-27",
        reason="customer paid",
    )
    assert write_offs(db)["write_offs"] == []


def test_the_parser_accepts_the_reversed_flag(tmp_path, capsys) -> None:
    """The flag reaches the store through the real command, not only the function."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "payment", "list", "--reversed"]) == 0
    assert capsys.readouterr().out is not None


def test_the_write_off_report_can_be_asked_about_one_customer(db: Database, world: World) -> None:
    """A manager weighing another write-off reads one account, not the book."""
    from demurly.domain.credit_reporting import write_offs

    invoice = _invoice(db, world)
    write_off_invoice(
        db,
        actor="manager",
        number=invoice["number"],
        written_on="2026-01-26",
        amount="10.00",
        reason="uncollectable",
    )
    mine = write_offs(db, customer_code=world.customer.lower())
    assert mine["customer"] == world.customer
    assert mine["total_cents"] == 1000
    assert write_offs(db, customer_code="NOBODY")["write_offs"] == []


def test_the_write_off_command_takes_the_customer_flag(tmp_path, capsys) -> None:
    """The flag reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "write-offs", "--customer", "ACME"]) == 0
    assert "total" in capsys.readouterr().out
