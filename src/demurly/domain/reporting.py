"""Report shapes: ageing buckets, unbilled work, revenue, disputes and exposure."""

from __future__ import annotations

from datetime import date
from typing import Any

from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.exposure import overdue, utilisation
from demurly.domain.money import format_cents
from demurly.domain.monthly_pack import monthly_pack, previous_month
from demurly.domain.vat import vat_return
from demurly.store import gauges, operations_reports, reports
from demurly.store.db import Database


def revenue(
    db: Database,
    *,
    customer_code: str | None = None,
    start_on: str | None = None,
    end_on: str | None = None,
    by_kind: bool = False,
) -> dict[str, Any]:
    """Issued invoice totals per month, optionally for one customer, a window or a kind split."""
    from demurly.store.money_days import check_window

    check_window(start_on, end_on)
    customer_code = customer_code.strip().upper() if customer_code else None
    accounts = [
        row
        for row in _revenue_customers(db, start_on=start_on, end_on=end_on)
        if customer_code is None or row["customer"] == customer_code
    ]
    return {
        "months": [
            {
                "month": row["month"],
                "invoices": int(row["invoices"]),
                "subtotal": format_cents(int(row["subtotal_cents"] or 0)),
                "discount": format_cents(int(row["discount_cents"] or 0)),
                "total": format_cents(int(row["total_cents"] or 0)),
            }
            for row in reports.revenue_by_month(
                db.connection,
                customer_code=customer_code,
                start_on=None
                if start_on is None
                else parse_date(start_on, field="start_on").isoformat(),
                end_on=None if end_on is None else parse_date(end_on, field="end_on").isoformat(),
            )
        ],
        "customer": customer_code,
        "window": [start_on, end_on] if start_on or end_on else None,
        "by_kind": by_kind,
        "customers": accounts,
        "by_segment": _roll_rows(
            db,
            [
                {
                    "customer": row["customer"],
                    "total_cents": int(row["amount_cents"]),
                    "invoices": int(row["invoices"]),
                }
                for row in accounts
            ],
            cents_keys=("total_cents",),
        ),
        "kinds": _revenue_kinds(db, customer_code=customer_code, start_on=start_on, end_on=end_on)
        if by_kind
        else [],
    }


def _revenue_customers(
    db: Database, *, start_on: str | None, end_on: str | None
) -> list[dict[str, Any]]:
    """The billed money split by the customer it came from."""
    return [
        {
            "customer": row["customer_code"],
            "invoices": int(row["invoices"]),
            "amount_cents": int(row["total_cents"] or 0),
            "amount": format_cents(int(row["total_cents"] or 0)),
        }
        for row in reports.revenue_by_customer(
            db.connection,
            start_on=None
            if start_on is None
            else parse_date(start_on, field="start_on").isoformat(),
            end_on=None if end_on is None else parse_date(end_on, field="end_on").isoformat(),
        )
    ]


def _revenue_kinds(
    db: Database,
    *,
    customer_code: str | None,
    start_on: str | None,
    end_on: str | None,
) -> list[dict[str, Any]]:
    """The billed money split by the charge kind it came from."""
    wanted = None if customer_code is None else customer_code.strip().upper()
    return [
        {
            "charge_kind": row["charge_kind"],
            "invoices": int(row["invoices"]),
            "amount_cents": int(row["amount_cents"] or 0),
            "amount": format_cents(int(row["amount_cents"] or 0)),
        }
        for row in reports.revenue_by_kind(
            db.connection,
            customer_code=wanted,
            start_on=None
            if start_on is None
            else parse_date(start_on, field="start_on").isoformat(),
            end_on=None if end_on is None else parse_date(end_on, field="end_on").isoformat(),
        )
    ]


def disputes(
    db: Database,
    *,
    as_of: str | None = None,
    customer_code: str | None = None,
    due_within: int | None = None,
) -> dict[str, Any]:
    """Dispute counts and waived money per status, plus how long the open ones sat.

    An open dispute freezes a period, so its age is the delay it is adding to the
    month. The oldest open dispute is the one a desk should look at first.
    ``due_within`` also lists the disputes whose promised decision falls in the
    next that many days, which is the list a desk works this week.
    """
    from demurly.domain.disputes import open_disputes

    day = today() if as_of is None else parse_date(as_of, field="as_of")
    waiting = [
        {
            "id": int(row["id"]),
            "container": row["container_number"],
            "charge_kind": row["charge_kind"],
            "opened_on": row["opened_on"],
            "opened_by": row["opened_by"],
            "days_open": max(0, days_between(parse_date(row["opened_on"], field="opened_on"), day)),
            "respond_by": row["respond_by"],
            "customer": row["customer_code"],
            "days_left": _days_left(row["respond_by"], day),
        }
        for row in open_disputes(db, customer_code=customer_code)
    ]
    waiting.sort(key=lambda item: item["days_open"], reverse=True)
    past_deadline = [
        item for item in waiting if item["days_left"] is not None and item["days_left"] < 0
    ]
    due_soon = [
        item
        for item in waiting
        if item["days_left"] is not None and 0 <= item["days_left"] <= (due_within or 0)
    ]
    due_soon.sort(key=lambda item: int(item["days_left"]))
    bands = [("0-7", 0, 7), ("8-30", 8, 30), ("31-60", 31, 60), ("60+", 61, None)]
    ageing = [
        {
            "band": label,
            "disputes": sum(
                1
                for item in waiting
                if item["days_open"] >= low and (high is None or item["days_open"] <= high)
            ),
        }
        for label, low, high in bands
    ]
    return {
        "ageing": ageing,
        "statuses": [
            {
                "status": row["status"],
                "disputes": int(row["disputes"]),
                "waived": format_cents(int(row["waived_cents"] or 0)),
            }
            for row in reports.dispute_statistics(db.connection, customer_code=customer_code)
        ],
        "open": waiting,
        "past_deadline": past_deadline,
        "due_soon": due_soon,
        "due_within": due_within,
        "oldest_open_days": waiting[0]["days_open"] if waiting else 0,
        "customer": customer_code,
    }


def _days_left(respond_by: str | None, day: date) -> int | None:
    """Days until a promised decision, negative once it is late."""
    if respond_by is None:
        return None
    return days_between(day, parse_date(respond_by, field="respond_by"))


def operations(db: Database, *, as_of: str) -> dict[str, Any]:
    """Container counts, open clocks and clock statistics."""
    day = parse_date(as_of, field="as_of")
    clocks = operations_reports.moves_awaiting_close(db.connection, as_of=day.isoformat())
    return {
        "as_of": format_date(day),
        "containers": [
            {"status": row["status"], "count": int(row["containers"])}
            for row in operations_reports.container_status_counts(db.connection)
        ],
        "open_clocks": [
            {
                "container": row["container_number"],
                "booking": row["booking_code"],
                "last_move": row["last_move"],
                "since": row["occurred_on"],
                "days_open": int(row["days_open"] or 0),
            }
            for row in clocks
        ],
        "clocks": [
            {
                "charge_kind": row["charge_kind"],
                "periods": int(row["periods"]),
                "average_elapsed_days": str(row["average_elapsed_days"]),
                "average_billable_days": str(row["average_billable_days"]),
                "amount": format_cents(int(row["amount_cents"] or 0)),
            }
            for row in operations_reports.clock_statistics(db.connection)
        ],
        "exposure": [
            {
                "carrier": row["carrier_code"],
                "periods": int(row["periods"]),
                "amount": format_cents(int(row["amount_cents"] or 0)),
            }
            for row in operations_reports.carrier_exposure(db.connection)
        ],
    }


def _roll_rows(
    db: Database, rows: list[dict[str, Any]], *, cents_keys: tuple[str, ...]
) -> list[dict[str, Any]]:
    """Any per-customer money report rolled up by segment."""
    from demurly.domain.segments import roll_up, segment_map

    return roll_up(rows, segments=segment_map(db), cents_keys=cents_keys)


def today() -> date:
    """The operator's calendar date, used when a report has no explicit as-of."""
    from demurly.store.db import now

    return now().date()


def metrics(db: Database, *, as_of: str | None = None) -> dict[str, int]:
    """Operational counters as a flat mapping."""
    conn = db.connection
    values = reports.counters(conn, as_of=as_of or today().isoformat())
    values.update(gauges.money_gauges(conn))
    values.update(gauges.credit_gauges(conn, as_of=as_of or today().isoformat()))
    return values


def prometheus_text(values: dict[str, int]) -> str:
    """Render counters in the Prometheus text exposition format."""
    lines: list[str] = []
    for name, value in values.items():
        help_text = METRIC_HELP.get(name, name.replace("_", " "))
        lines.append(f"# HELP demurly_{name} {help_text}")
        lines.append(f"# TYPE demurly_{name} gauge")
        lines.append(f"demurly_{name} {value}")
    return "\n".join(lines) + "\n"


__all__ = [
    "metrics",
    "monthly_pack",
    "operations",
    "overdue",
    "previous_month",
    "prometheus_text",
    "revenue",
    "today",
    "utilisation",
    "vat_return",
]


METRIC_HELP: dict[str, str] = {
    "containers_in_service": "Containers that have not been retired",
    "containers_total": "Containers registered",
    "bookings_open": "Bookings still open",
    "periods_awaiting_invoice": "Closed periods no invoice has claimed",
    "periods_disputed": "Periods frozen by an open dispute",
    "disputes_open": "Disputes waiting for a decision",
    "dispute_oldest_days": "Age of the oldest open dispute, in days",
    "invoices_open": "Invoices issued or partly paid",
    "periods_no_charge": "Periods whose free time covered the whole window",
    "containers_retired": "Containers retired from service",
    "invoiced_cents": "Total invoiced, in cents",
    "paid_cents": "Total allocated payments, in cents",
    "unbilled_cents": "Closed periods not yet invoiced, in cents",
    "credit_holds_open": "Accounts stopped by hand and not yet released",
    "credit_hold_oldest_days": "Age of the oldest standing credit stop, in days",
    "credit_late_invoices": "Invoices more than sixty days past due",
    "credit_late_cents": "Balance more than sixty days past due, in cents",
    "promises_standing": "Promises to pay that nobody has settled yet",
    "promises_late": "Promises whose date has passed with no money",
    "promised_cents": "Money promised on standing promises, in cents",
    "promises_broken": "Promises marked broken, over the life of the book",
    "promises_late_90": "Promises whose date passed more than ninety days ago",
    "chases_due": "Chase follow-ups that have come due on open promises",
}


def revenue_by_carrier(
    db: Database,
    *,
    start_on: str | None = None,
    end_on: str | None = None,
    customer_code: str | None = None,
) -> list[dict[str, Any]]:
    """The billed money split by the carrier whose trade produced it.

    An invoice is issued to a customer, but the trade behind it belongs to a
    carrier: its free time decided how many days were billable and its releases
    decided when the clock started. Reading revenue per carrier is how the desk
    sees which relationship is worth the negotiation it takes to keep.
    """
    from demurly.store.query import fetch_all

    rows = fetch_all(
        db.connection,
        """
        SELECT ca.code AS carrier, COUNT(DISTINCT v.id) AS invoices,
               SUM(v.amount_cents) AS amount_cents
        FROM line_events v
        JOIN charge_periods p ON p.id = v.period_id
        JOIN bookings b ON b.id = p.booking_id
        JOIN carriers ca ON ca.id = b.carrier_id
        WHERE v.period_id IS NOT NULL AND (:customer IS NULL OR v.customer_id IN
            (SELECT id FROM customers WHERE code=upper(:customer)))
          AND (:start_on IS NULL OR v.issued_on >= :start_on)
          AND (:end_on IS NULL OR v.issued_on <= :end_on)
        GROUP BY ca.code
        ORDER BY amount_cents DESC, ca.code
        """,
        {
            "customer": customer_code,
            "start_on": None
            if start_on is None
            else parse_date(start_on, field="start_on").isoformat(),
            "end_on": None if end_on is None else parse_date(end_on, field="end_on").isoformat(),
        },
    )
    total = sum(int(row["amount_cents"] or 0) for row in rows)
    return [
        {
            "carrier": row["carrier"],
            "invoices": int(row["invoices"]),
            "amount_cents": int(row["amount_cents"] or 0),
            "amount": format_cents(int(row["amount_cents"] or 0)),
            "share": round(100.0 * int(row["amount_cents"] or 0) / total, 1) if total else 0.0,
        }
        for row in rows
    ]
