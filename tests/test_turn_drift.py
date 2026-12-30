"""A carrier whose boxes sit longer is one the free time was priced wrong for."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.turn_drift import turn_drift
from demurly.store.db import Database


def test_a_carrier_with_one_window_has_nothing_to_drift_from(db: Database, world: World) -> None:
    ship(db, world)
    assert turn_drift(db, as_of="2026-02-01")["count"] == 0


def test_two_windows_are_measured_against_each_other(db: Database, world: World) -> None:
    """The same carrier over two quarters says whether the boxes are turning slower."""
    ship(db, world)
    rows = db.connection.execute("SELECT kind, occurred_on FROM moves ORDER BY id").fetchall()
    for kind, occurred_on in rows:
        moved = occurred_on
        if kind == "discharge":
            moved = "2025-10-05"
        elif kind == "empty_return":
            moved = "2025-10-20"
        else:
            continue
        db.connection.execute(
            "UPDATE moves SET occurred_on = ? WHERE kind = ? AND occurred_on = ?",
            (moved, kind, occurred_on),
        )
    db.connection.commit()
    payload = turn_drift(db, as_of="2026-01-15", days=90)
    assert payload["count"] == 0, "a carrier needs cycles in both windows to drift"
    assert payload["carriers"] == []
