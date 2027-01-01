"""The operations reports: clocks, containers, moves, carriers and utilisation.

The money reports stay in `reports.py`; these count equipment and time, and they
read the same gauges.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.store import fragments
from demurly.store.query import fetch_all


def clock_statistics(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Average elapsed and billable days per charge kind."""
    return fetch_all(
        conn,
        """
        SELECT charge_kind,
               count(*) AS periods,
               round(avg(elapsed_days), 2) AS average_elapsed_days,
               round(avg(billable_days), 2) AS average_billable_days,
               sum(amount_cents) AS amount_cents
        FROM charge_periods
        WHERE status <> 'void'
        GROUP BY charge_kind
        ORDER BY charge_kind
        """,
    )


def container_status_counts(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Container counts per status."""
    return fetch_all(
        conn,
        """
        SELECT status, count(*) AS containers FROM containers
        GROUP BY status
        ORDER BY status
        """,
    )


def unbilled_by_kind(
    conn: sqlite3.Connection, customer_code: str | None = None
) -> list[dict[str, Any]]:
    """Unbilled money split by what kind of charge it is.

    Demurrage and detention go wrong for different reasons, so a month-end run that
    sees one total cannot tell whether the desk is slow at the terminal or slow
    after the gate.
    """
    return fetch_all(
        conn,
        fragments.compose(
            fragments.PERIOD_AMOUNTS,
            """
        SELECT p.charge_kind AS kind,
               count(*) AS periods,
               sum(CASE WHEN p.status = 'closed' THEN p.billable_cents ELSE 0 END)
                   AS unbilled_cents,
               sum(CASE WHEN p.status = 'invoiced' THEN p.billable_cents ELSE 0 END)
                   AS invoiced_cents
        FROM period_amounts p
        JOIN bookings b ON b.id=p.booking_id
        JOIN customers c ON c.id=b.customer_id
        WHERE p.status <> 'void' AND (:customer IS NULL OR c.code=:customer)
        GROUP BY p.charge_kind
        ORDER BY unbilled_cents DESC, p.charge_kind
        """,
        ),
        {"customer": customer_code},
    )


def period_totals_by_customer(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Billed and unbilled totals per customer."""
    return fetch_all(
        conn,
        fragments.compose(
            fragments.PERIOD_AMOUNTS,
            """
        SELECT c.code AS customer_code,
               count(*) AS periods,
               sum(p.amount_cents) AS amount_cents,
               sum(CASE WHEN p.status = 'invoiced' THEN p.billable_cents ELSE 0 END)
                   AS invoiced_cents,
               sum(CASE WHEN p.status = 'closed' THEN p.billable_cents ELSE 0 END)
                   AS unbilled_cents,
               sum(p.amount_cents-p.billable_cents)
                   AS waived_cents
        FROM period_amounts p
        JOIN bookings b ON b.id = p.booking_id
        JOIN customers c ON c.id = b.customer_id
        WHERE p.status <> 'void'
        GROUP BY c.code
        ORDER BY amount_cents DESC, c.code
        """,
        ),
    )


_AWAITING_CLOSE = fragments.compose(
    """
    SELECT c.number AS container_number, b.code AS booking_code,
           m.kind AS last_move, m.occurred_on,
           julianday(:as_of) - julianday(m.occurred_on) AS days_open
    FROM containers c
    """,
    fragments.LATEST_MOVE_JOIN,
    """
    JOIN bookings b ON b.id = m.booking_id
    WHERE c.status IN ('discharged', 'gated_out')
    ORDER BY days_open DESC
    """,
)


def moves_awaiting_close(conn: sqlite3.Connection, *, as_of: str) -> list[dict[str, Any]]:
    """Containers whose newest move still leaves a clock running."""
    return fetch_all(
        conn,
        _AWAITING_CLOSE,
        {"as_of": as_of},
    )


def carrier_exposure(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Billed and unbilled money per carrier, for exposure reviews."""
    return fetch_all(
        conn,
        """
        SELECT k.code AS carrier_code,
               count(*) AS periods,
               sum(p.amount_cents) AS amount_cents
        FROM charge_periods p
        JOIN containers c ON c.id = p.container_id
        JOIN carriers k ON k.id = c.carrier_id
        WHERE p.status <> 'void'
        GROUP BY k.code
        ORDER BY amount_cents DESC, k.code
        """,
    )


def utilisation_by_carrier(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Equipment days, TEU-days and free-time consumption per carrier."""
    return fetch_all(
        conn,
        """
        SELECT k.code AS carrier_code,
               count(DISTINCT c.id) AS containers,
               sum(t.nominal_teu) AS teu,
               count(p.id) AS periods,
               sum(p.elapsed_days) AS elapsed_days,
               sum(p.billable_days) AS billable_days,
               sum(t.nominal_teu * p.elapsed_days) AS teu_days
        FROM charge_periods p
        JOIN containers c ON c.id = p.container_id
        JOIN container_types t ON t.id = c.type_id
        JOIN carriers k ON k.id = c.carrier_id
        WHERE p.status <> 'void'
        GROUP BY k.code
        ORDER BY teu_days DESC, k.code
        """,
    )


__all__ = [
    "carrier_exposure",
    "clock_statistics",
    "container_status_counts",
    "moves_awaiting_close",
    "period_totals_by_customer",
    "utilisation_by_carrier",
]
