"""The end-of-day sweep: every credit a customer holds, applied to what they owe."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.credits import settle_account
from demurly.domain.invoices import create_invoice
from demurly.domain.payments import record_payment
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, PaymentMethod
from demurly.store import audit
from demurly.store.db import Database


def _deposit(db: Database, world: World, amount: str) -> int:
    """Money that arrived before there was an invoice to put it against."""
    ship(db, world)
    outcome = record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-02",
        amount=amount,
        method=PaymentMethod.BANK_TRANSFER,
        reference="DEP-1",
        allow_credit=True,
    )
    return int(outcome["payment"]["id"])


def _invoice(db: Database, world: World, *, issued_on: str = "2026-01-24") -> dict:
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


def test_the_sweep_settles_the_invoice_a_deposit_was_waiting_for(
    db: Database, world: World
) -> None:
    """Money in the bank should not sit on account once the invoice lands."""
    payment_id = _deposit(db, world, "20.00")
    invoice = _invoice(db, world)
    outcome = settle_account(db, actor="cashier", customer_code=world.customer)
    assert outcome["applied"] == "20.00"
    assert outcome["left"] == "0.00"
    assert outcome["allocations"] == [
        {
            "payment": payment_id,
            "invoice": invoice["number"],
            "amount_cents": 2000,
            "amount": "20.00",
        }
    ]
    entries = audit.recent(db.connection, limit=3)
    assert entries[0]["action"] == "payment.applied"
    assert entries[0]["detail"]["swept"] is True


def test_a_deposit_bigger_than_the_invoice_leaves_the_rest_on_account(
    db: Database, world: World
) -> None:
    """Only what the invoice still owes is taken; the rest stays the customer's."""
    _deposit(db, world, "50.00")
    _invoice(db, world)
    outcome = settle_account(db, actor="cashier", customer_code=world.customer)
    assert outcome["applied"] == "30.00"
    assert outcome["left"] == "20.00"


def test_the_sweep_does_nothing_when_the_account_holds_no_credit(
    db: Database, world: World
) -> None:
    """No credit means no work, and the answer says so rather than guessing."""
    ship(db, world)
    _invoice(db, world)
    outcome = settle_account(db, actor="cashier", customer_code=world.customer)
    assert outcome["allocations"] == []
    assert outcome["applied"] == "0.00"
    assert outcome["left"] == "0.00"


def test_the_sweep_leaves_the_credit_alone_when_nothing_is_open(db: Database, world: World) -> None:
    """A deposit with no invoice to pay stays on account, untouched."""
    _deposit(db, world, "40.00")
    outcome = settle_account(db, actor="cashier", customer_code=world.customer)
    assert outcome["allocations"] == []
    assert outcome["left"] == "40.00"


def test_the_settle_command_reports_what_it_applied(tmp_path, capsys) -> None:
    """The parser carries the customer through to the sweep."""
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
    assert main(["--db", str(db), "payment", "settle", "--customer", "ACME", "--actor", "d"]) == 0
    out = capsys.readouterr().out
    assert "applied\t0.00" in out
    assert "left\t0.00" in out


def test_a_dry_run_shows_the_plan_without_touching_the_ledger(db: Database, world: World) -> None:
    """A cashier checks the sweep before it moves real money."""
    _deposit(db, world, "20.00")
    invoice = _invoice(db, world)
    preview = settle_account(db, actor="cashier", customer_code=world.customer, dry_run=True)
    assert preview["dry_run"] is True
    assert preview["applied"] == "20.00"
    assert [item["invoice"] for item in preview["allocations"]] == [invoice["number"]]
    from demurly.domain.invoices import invoice_view

    assert invoice_view(db, invoice["number"])["outstanding_cents"] == 3000


def test_the_real_sweep_after_a_dry_run_still_applies(db: Database, world: World) -> None:
    """A preview must not spend the credit it showed."""
    _deposit(db, world, "20.00")
    _invoice(db, world)
    settle_account(db, actor="cashier", customer_code=world.customer, dry_run=True)
    real = settle_account(db, actor="cashier", customer_code=world.customer)
    assert real["dry_run"] is False
    assert real["applied"] == "20.00"
    assert settle_account(db, actor="cashier", customer_code=world.customer)["applied"] == "0.00"


def test_the_settle_command_takes_the_dry_run_flag(tmp_path, capsys) -> None:
    """The preview reaches the sweep through the real parser."""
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
    assert (
        main(
            [
                "--db",
                str(db),
                "--json",
                "payment",
                "settle",
                "--customer",
                "ACME",
                "--actor",
                "desk",
                "--dry-run",
            ]
        )
        == 0
    )
    assert '"dry_run": true' in capsys.readouterr().out


def test_the_end_of_day_sweep_covers_every_account_with_credit(db: Database, world: World) -> None:
    """One run of the job has to add up to the bank statement."""
    from demurly.domain.credits import settle_every_account

    _deposit(db, world, "50.00")
    _invoice(db, world)
    outcome = settle_every_account(db, actor="cashier")
    assert outcome["applied"] == "30.00"
    assert [row["customer"] for row in outcome["customers"]] == [world.customer]
    assert outcome["customers"][0]["allocations"] == 1


def test_the_end_of_day_sweep_skips_accounts_with_nothing_to_do(db: Database, world: World) -> None:
    """A clean account should not appear as a line of zeroes."""
    from demurly.domain.credits import settle_every_account

    ship(db, world)
    _invoice(db, world)
    outcome = settle_every_account(db, actor="cashier")
    assert outcome["customers"] == []
    assert outcome["applied"] == "0.00"


def test_the_end_of_day_sweep_can_be_previewed(db: Database, world: World) -> None:
    """The preview of the whole book must not spend anything either."""
    from demurly.domain.credits import settle_every_account

    _deposit(db, world, "50.00")
    _invoice(db, world)
    preview = settle_every_account(db, actor="cashier", dry_run=True)
    assert preview["dry_run"] is True
    assert preview["applied"] == "30.00"
    assert settle_every_account(db, actor="cashier")["applied"] == "30.00"


def test_the_settle_command_needs_a_customer_or_all(tmp_path, capsys) -> None:
    """A sweep that names nothing must not guess at the whole book."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "payment", "settle", "--actor", "desk"]) != 0
    assert "name a customer" in capsys.readouterr().err
    assert (
        main(
            ["--db", str(db), "payment", "settle", "--all", "--customer", "ACME", "--actor", "desk"]
        )
        != 0
    )


def test_the_settle_command_sweeps_the_book(tmp_path, capsys) -> None:
    """--all is the end-of-day run and reports what it applied."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "payment", "settle", "--all", "--actor", "desk"]) == 0
    assert "applied\t0.00" in capsys.readouterr().out
