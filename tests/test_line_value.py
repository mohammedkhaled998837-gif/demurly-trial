"""A line worth five pounds is a fee somebody keyed."""

from __future__ import annotations

from conftest import World
from demurly.domain.line_value import line_value
from demurly.store.db import Database
from money_helpers import invoice


def test_a_single_line_bill_carries_its_whole_value_on_one_line(db: Database, world: World) -> None:
    invoice(db, world, number="INV-1", total="50.00", due_on="2026-02-01")
    payload = line_value(db)
    assert payload["count"] == 1
    assert payload["lines"] == 1
    assert payload["amount"] == "50.00"
    assert payload["per_line"] == "50.00"
    entry = payload["accounts"][0]
    assert entry["customer"] == world.customer
    assert entry["per_line"] == "50.00"
    assert entry["lines_per_invoice"] == 1.0


def test_an_empty_book_answers_with_zeroes(db: Database, world: World) -> None:
    payload = line_value(db)
    assert payload["count"] == 0
    assert payload["lines"] == 0
    assert payload["per_line"] == "0.00"
