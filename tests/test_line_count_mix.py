"""A book of one-line bills is raised from a clock; a long bill is assembled by hand."""

from __future__ import annotations

from conftest import World
from demurly.domain.line_count_mix import line_count_mix
from demurly.store import billing
from demurly.store.db import Database
from money_helpers import invoice


def _add_line(db: Database, invoice_id: int, cents: int) -> None:
    with db.transaction() as conn:
        billing.insert_line(
            conn,
            invoice_id=invoice_id,
            period_id=None,
            description="extra",
            quantity_days=1,
            unit_cents=cents,
            amount_cents=cents,
        )


def test_a_single_line_bill_lands_in_the_first_band(db: Database, world: World) -> None:
    invoice(db, world, number="INV-1", total="40.00", due_on="2026-02-01")
    payload = line_count_mix(db)
    assert payload["invoices"] == 1
    assert payload["average_lines"] == 1.0
    assert payload["bands"][0]["band"] == "one line"
    assert payload["bands"][0]["share"] == 100.0


def test_a_bill_with_four_lines_is_its_own_band(db: Database, world: World) -> None:
    invoice_id = invoice(db, world, number="INV-1", total="40.00", due_on="2026-02-01")
    for _ in range(3):
        _add_line(db, invoice_id, 100)
    payload = line_count_mix(db)
    assert payload["average_lines"] == 4.0
    counts = {row["band"]: row["invoices"] for row in payload["bands"]}
    assert counts["four to six"] == 1
    assert counts["one line"] == 0
    assert payload["empty_bills"] == 0
