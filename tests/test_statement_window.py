"""A statement for a window: the quarter a customer asked for, settled rows and all."""

from __future__ import annotations

from pathlib import Path

from conftest import World, ship
from demurly.domain.invoices import create_invoice, void_invoice
from demurly.domain.payments import record_payment
from demurly.domain.period_admin import compute_period
from demurly.domain.statement import statement
from demurly.specs.enums import ChargeKind, PaymentMethod
from demurly.store.db import Database


def _invoice(db: Database, world: World, issued_on: str, kind: ChargeKind) -> dict:
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=kind,
    )
    return create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on=issued_on
    ).invoice


def _world(db: Database, world: World) -> None:
    ship(db, world)
    january = _invoice(db, world, "2026-01-24", ChargeKind.DEMURRAGE)
    _invoice(db, world, "2026-02-24", ChargeKind.DETENTION)
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        amount=january["total_cents"] / 100 if False else "30.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-1",
        invoice_number=january["number"],
    )


def test_the_window_statement_carries_settled_invoices_too(db: Database, world: World) -> None:
    _world(db, world)
    open_only = statement(db, customer_code=world.customer, as_of="2026-03-01")
    window = statement(
        db,
        customer_code=world.customer,
        as_of="2026-03-01",
        start_on="2026-01-01",
        end_on="2026-01-31",
    )
    assert len(window["invoices"]) == 1
    assert window["invoices"][0]["settled"] is True
    assert window["invoices"][0]["outstanding"] == "0.00"
    assert [row["number"] for row in open_only["invoices"]] == ["INV-2026-00002"]
    assert window["window"] == ["2026-01-01", "2026-01-31"]


def test_a_later_void_keeps_the_invoice_in_the_earlier_window(db: Database, world: World) -> None:
    ship(db, world)
    invoice = _invoice(db, world, "2026-01-24", ChargeKind.DEMURRAGE)
    void_invoice(db, actor="billing", number=invoice["number"], reason="raised twice")
    window = statement(
        db,
        customer_code=world.customer,
        as_of="2026-03-01",
        start_on="2026-01-01",
        end_on="2026-01-31",
    )
    assert [r["number"] for r in window["invoices"]] == [invoice["number"]]
    assert window["outstanding"] == "30.00"


def test_the_window_statement_exports_as_csv(db: Database, world: World, tmp_path: Path) -> None:
    from demurly.domain.csv_export_accounting import export_statement

    ship(db, world)
    _invoice(db, world, "2026-01-24", ChargeKind.DEMURRAGE)
    path = tmp_path / "statement.csv"
    result = export_statement(
        db,
        path=path,
        customer_code=world.customer,
        as_of="2026-03-01",
        start_on="2026-01-01",
        end_on="2026-01-31",
    )
    assert result["rows"] == 1
    assert path.exists()


def test_the_statement_shows_money_the_customer_holds(db: Database, world: World) -> None:
    """Money on account is theirs, so the statement names it instead of netting it."""
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-10",
        amount="40.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="DEP-ST",
        allow_credit=True,
    )
    account = statement(db, customer_code=world.customer, as_of="2026-01-20")
    assert account["outstanding_cents"] == 0
    assert account["credit"] == "40.00"


def test_the_statement_says_which_trade_the_customer_is_in(db: Database, world: World) -> None:
    """A statement that goes to a manager should say what the account is."""
    from demurly.domain.registry import update_customer_terms
    from demurly.domain.segment_policies import set_segment_policy
    from demurly.domain.statement import statement

    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    set_segment_policy(db, actor="desk", segment="nvocc", payment_terms_days=45)
    payload = statement(db, customer_code=world.customer, as_of="2026-03-10")
    assert payload["segment"] == "NVOCC"
    assert payload["policy_terms"] == 45


def test_a_customer_with_no_segment_says_nothing_about_one(db: Database, world: World) -> None:
    """An empty segment is not a segment called nothing."""
    from demurly.domain.statement import statement

    payload = statement(db, customer_code=world.customer, as_of="2026-03-10")
    assert payload["segment"] == ""
    assert payload["policy_terms"] is None


def test_the_statement_says_when_each_promise_was_last_chased(db: Database, world: World) -> None:
    """A promise nobody chased reads differently from one chased twice."""
    from demurly.domain.promise_chases import chase_promise
    from demurly.domain.promises import promise_payment
    from demurly.domain.statement import statement
    from demurly.specs.enums import ChaseChannel

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice.invoice["number"],
        promised_on="2026-02-20",
        amount="30.00",
    )
    chase_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        chased_on="2026-02-18",
        channel=ChaseChannel.CALL,
    )
    payload = statement(db, customer_code=world.customer, as_of="2026-02-25")
    assert payload["promises"][0]["last_chased_on"] == "2026-02-18"


def test_a_statement_says_which_invoices_are_paid_in_parts(db: Database, world: World) -> None:
    """A plan moved the date on both sides, so the statement has to show it."""
    from conftest import ship
    from demurly.domain.instalments import create_plan
    from demurly.domain.invoices import create_invoice
    from demurly.domain.period_admin import compute_period
    from demurly.domain.statement import statement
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
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    payload = statement(db, customer_code=world.customer, as_of="2026-02-20")
    assert payload["plans"][0]["plan_id"] == plan["plan_id"]
    assert payload["plan_parts_left"] == 2
    assert payload["on_plan"] == "30.00"
    assert payload["invoices"][0]["plan"] == plan["plan_id"]


def test_a_statement_without_a_plan_says_nothing_about_one(db: Database, world: World) -> None:
    """The empty case is a statement that reads exactly as it did before."""
    from demurly.domain.statement import statement

    payload = statement(db, customer_code=world.customer, as_of="2026-02-20")
    assert payload["plans"] == []
    assert payload["on_plan"] == "0.00"
    assert payload["plan_parts_left"] == 0


def test_a_statement_shows_the_cheques_in_the_drawer(db: Database, world: World) -> None:
    """A customer who paid by post-dated cheque is not a customer who has not paid."""
    from demurly.domain.cheques import register_cheque
    from demurly.domain.statement import statement

    register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        due_on="2026-03-01",
        amount="12.50",
        reference="CHQ-6001",
        bank="NBE",
    )
    payload = statement(db, customer_code=world.customer, as_of="2026-02-10")
    assert payload["cheques_held"] == "12.50"
    assert payload["cheques"][0]["reference"] == "CHQ-6001"
