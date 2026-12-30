"""Goodwill waivers: the desk giving up part of a period before it is billed."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.invoices import create_invoice, preview_invoice
from demurly.domain.period_adjust import waive_period
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _period(db: Database, world: World) -> dict:
    ship(db, world)
    return compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )


def _waive(db: Database, period_id: int, amount: str = "10.00") -> dict:
    return waive_period(
        db,
        actor="desk",
        period_id=period_id,
        waived_on="2026-01-20",
        amount=amount,
        reason="goodwill after the berth delay",
    )


def test_a_goodwill_waiver_reduces_what_the_invoice_asks_for(db: Database, world: World) -> None:
    period = _period(db, world)
    _waive(db, int(period["id"]))
    preview = preview_invoice(db, customer_code=world.customer, issued_on="2026-01-24")
    assert preview.total_cents == 2000
    assert "waiver 10.00" in preview.lines[0]["description"]


def test_two_waivers_add_up_and_cannot_pass_the_period_amount(db: Database, world: World) -> None:
    period = _period(db, world)
    _waive(db, int(period["id"]), "20.00")
    with pytest.raises(DemurlyError) as caught:
        _waive(db, int(period["id"]), "15.00")
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_a_period_waived_in_full_is_not_invoiced(db: Database, world: World) -> None:
    period = _period(db, world)
    _waive(db, int(period["id"]), "30.00")
    with pytest.raises(DemurlyError) as caught:
        create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    assert caught.value.code is ErrorCode.NOTHING_TO_INVOICE


def test_a_waiver_after_the_invoice_is_refused(db: Database, world: World) -> None:
    period = _period(db, world)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    with pytest.raises(DemurlyError) as caught:
        _waive(db, int(period["id"]))
    assert caught.value.code is ErrorCode.PERIOD_STATE


def test_the_period_view_lists_the_waivers_and_their_total(db: Database, world: World) -> None:
    from demurly.domain.clock_admin import period_view

    period = _period(db, world)
    _waive(db, int(period["id"]), "12.00")
    view = period_view(db, int(period["id"]))
    assert view["waived_cents"] == 1200
    assert view["waivers"][0]["reason"] == "goodwill after the berth delay"
    assert view["waivers"][0]["created_by"] == "desk"
