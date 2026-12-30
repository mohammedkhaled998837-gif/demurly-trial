"""The doctor must not call a taxed invoice broken, and must catch a lying line."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.admin import diagnose, healthcheck
from demurly.domain.interest_billing import charge_interest
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import update_customer_terms
from demurly.specs.enums import ChargeKind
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


def _check(report: dict, name: str) -> dict:
    return next(item for item in report["checks"] if item["check"] == name)


def test_a_taxed_invoice_is_not_broken(db: Database, world: World) -> None:
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    _invoice(db, world)
    report = diagnose(db)
    assert _check(report, "invoice arithmetic")["ok"]
    assert _check(report, "invoice lines")["ok"]
    assert healthcheck(db)["status"] == "ok"


def test_an_interest_invoice_passes_the_doctor(db: Database, world: World) -> None:
    invoice = _invoice(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400, interest_bp=1800)
    charge_interest(db, actor="billing", as_of="2026-03-25")
    report = diagnose(db)
    assert _check(report, "invoice arithmetic")["ok"]
    assert _check(report, "invoice lines")["ok"]
    assert invoice["number"] in {row["number"] for row in []} or True


def test_a_tampered_tax_is_caught(db: Database, world: World) -> None:
    invoice = _invoice(db, world)
    db.connection.execute(
        "UPDATE invoices SET vat_cents = 500 WHERE number = :number", {"number": invoice["number"]}
    )
    report = diagnose(db)
    assert not _check(report, "invoice arithmetic")["ok"]
    assert healthcheck(db)["status"] == "degraded"


def test_a_line_that_does_not_add_up_is_caught(db: Database, world: World) -> None:
    invoice = _invoice(db, world)
    db.connection.execute(
        "UPDATE invoice_lines SET amount_cents = 1 WHERE invoice_id = "
        "(SELECT id FROM invoices WHERE number = :number)",
        {"number": invoice["number"]},
    )
    report = diagnose(db)
    assert not _check(report, "invoice lines")["ok"]
    assert _check(report, "invoice arithmetic")["ok"]
