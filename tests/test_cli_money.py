"""The money commands, run from the parser a user actually types into.

Every command here goes through `main(argv)` rather than through the service, so
a command that is documented but never registered - the failure where a user
types it and gets "invalid choice" - is caught before a tag goes out.
"""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


@pytest.fixture
def billed(db: Database, world: World) -> str:
    """One invoice on a real ledger, and its number."""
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
    ).invoice
    return str(invoice["number"])


def _run(db: Database, *arguments: str) -> int:
    return main(["--db", str(db.path), *arguments])


def test_a_credit_note_and_its_withdrawal_run_from_the_parser(
    db: Database, billed: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Both commands exist in the parser and do what they say."""
    assert (
        _run(
            db,
            "invoice",
            "credit",
            "--number",
            billed,
            "--issued",
            "2026-01-25",
            "--amount",
            "10.00",
            "--reason",
            "rate applied twice",
            "--actor",
            "billing",
        )
        == 0
    )
    assert "credited" in capsys.readouterr().out

    assert (
        _run(
            db,
            "invoice",
            "reverse-credit",
            "--number",
            billed,
            "--reversed-on",
            "2026-01-26",
            "--reason",
            "raised in error",
            "--actor",
            "manager",
        )
        == 0
    )
    assert "credited\t0.00" in capsys.readouterr().out


def test_a_write_off_and_its_withdrawal_run_from_the_parser(
    db: Database, billed: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        _run(
            db,
            "invoice",
            "write-off",
            "--number",
            billed,
            "--written-on",
            "2026-01-26",
            "--amount",
            "5.00",
            "--reason",
            "short-paid",
            "--actor",
            "manager",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        _run(
            db,
            "invoice",
            "reverse-write-off",
            "--number",
            billed,
            "--reversed-on",
            "2026-01-27",
            "--reason",
            "collected after all",
            "--actor",
            "manager",
        )
        == 0
    )
    assert "written_off\t0.00" in capsys.readouterr().out


def test_voiding_a_credited_invoice_is_refused_on_the_terminal(
    db: Database, billed: str, capsys: pytest.CaptureFixture[str]
) -> None:
    _run(
        db,
        "invoice",
        "credit",
        "--number",
        billed,
        "--issued",
        "2026-01-25",
        "--amount",
        "10.00",
        "--reason",
        "rate applied twice",
        "--actor",
        "billing",
    )
    capsys.readouterr()
    assert _run(db, "invoice", "void", "--number", billed, "--reason", "wrong", "--actor", "m") == 1
    printed = capsys.readouterr()
    assert "reverse them before voiding" in (printed.out + printed.err)


def test_a_bank_row_is_allocated_against_the_balance_a_credit_note_left(
    db: Database, world: World, tmp_path
) -> None:
    """The import goes through the same allocator, so the same rule applies."""
    from demurly.domain.bank_import import import_payments
    from demurly.domain.invoice_adjustments import credit_invoice
    from demurly.store import billing, organisation

    customer = organisation.get_customer(db.connection, world.customer)
    for number, total, due in (("INV-A", 10000, "2026-01-10"), ("INV-B", 5000, "2026-02-10")):
        with db.transaction() as conn:
            invoice_id = billing.create_invoice(
                conn,
                number=number,
                customer_id=int(customer["id"]),
                issued_on="2026-01-05",
                due_on=due,
                subtotal_cents=total,
                discount_cents=0,
                vat_cents=0,
                total_cents=total,
            )
            billing.insert_line(
                conn,
                invoice_id=invoice_id,
                period_id=None,
                description="charges",
                quantity_days=1,
                unit_cents=total,
                amount_cents=total,
            )
    credit_invoice(
        db, actor="billing", number="INV-A", issued_on="2026-01-20", amount="40.00", reason="again"
    )

    bank = tmp_path / "bank.csv"
    bank.write_text(
        "customer,received_on,amount,method,reference,invoice\n"
        f"{world.customer},2026-02-15,110.00,bank_transfer,REF-500,\n",
        encoding="utf-8",
    )
    report = import_payments(db, actor="cashier", path=bank)
    assert report.accepted == 1
    # INV-A is settled by a payment and a credit note, so it reads credited;
    # what matters is that neither invoice is left owing.
    assert billing.get_invoice(db.connection, "INV-A")["status"] == "credited"
    assert billing.get_invoice(db.connection, "INV-B")["status"] == "paid"


def test_the_customer_book_survives_an_export_and_import_after_adjustments(
    db: Database, world: World, tmp_path
) -> None:
    """Terms changed after a credit note still travel: the file is the book."""
    from demurly.domain.customer_import import import_customers
    from demurly.domain.register_export import export_customers
    from demurly.domain.registry import update_customer_terms
    from demurly.store import organisation

    update_customer_terms(
        db, actor="manager", code=world.customer, credit_limit_cents=25000, vat_bp=1400
    )
    path = tmp_path / "customers.csv"
    export_customers(db, path=path)

    other = Database.create(tmp_path / "other.db")
    try:
        report = import_customers(other, actor="setup", path=path)
        assert report.rejected == []
        landed = organisation.get_customer(other.connection, world.customer)
        assert int(landed["credit_limit_cents"]) == 25000
        assert int(landed["vat_bp"]) == 1400
    finally:
        other.close()


def test_the_fleet_and_booking_registers_round_trip_after_changes(
    db: Database, world: World, tmp_path
) -> None:
    """The owner a container was registered with travels with the fleet register."""
    from demurly.domain.csv_io import import_containers
    from demurly.domain.register_export import export_bookings, export_containers
    from demurly.domain.registry import (
        register_carrier,
        register_container,
        register_container_type,
        register_customer,
    )
    from demurly.domain.setup_import import import_bookings
    from demurly.store import equipment, organisation

    # The owner is set when the container is registered, so a second box carries it.
    owned = "MSKU1234565"
    register_container(
        db,
        actor="desk",
        number=owned,
        type_code=world.type_code,
        carrier_code=world.carrier,
        owner_code=world.customer,
    )

    fleet = tmp_path / "containers.csv"
    export_containers(db, path=fleet)
    seasons = tmp_path / "bookings.csv"
    export_bookings(db, path=seasons)

    other = Database.create(tmp_path / "other.db")
    try:
        register_carrier(other, actor="setup", code=world.carrier, name="Maersk Line")
        register_customer(other, actor="setup", code=world.customer, name="Acme Trading")
        register_container_type(
            other, actor="setup", code=world.type_code, name="40ft high cube", nominal_teu=2
        )
        assert import_containers(other, actor="setup", path=fleet).rejected == []
        assert import_bookings(other, actor="setup", path=seasons).rejected == []
        landed = equipment.get_container(other.connection, owned)
        owner = organisation.get_customer(other.connection, world.customer)
        assert int(landed["owner_customer_id"]) == int(owner["id"])
    finally:
        other.close()
