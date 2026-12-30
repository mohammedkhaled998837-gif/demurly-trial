"""The desk's day: everything that is due to be touched today, in one list.

A controller starts the morning with six reports open and a notebook, and the
first hour goes on working out which of them matters today. The worklist answers
that once: the promises due, the chases somebody scheduled for today, the cheques
that can be presented this week, the disputes past their promised date, and the
parts of plans falling due. Each line says what it is, whose it is and what to do
about it, so the list can be worked from the top down.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all

KINDS = ("promise", "chase", "cheque", "dispute", "plan")


def worklist(
    db: Database,
    *,
    as_of: str,
    within: int = 7,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """What the desk owes somebody today: money to chase, paper to present, answers due.

    A line is only on the list if it is due today or already late, plus the paper
    that can be presented inside the window: a cheque that falls due next month is
    not today's work, and putting it there is how a list stops being read.
    """
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    items: list[dict[str, Any]] = []
    items.extend(_promises(db, day=day, wanted=wanted))
    items.extend(_chases(db, day=day, wanted=wanted))
    items.extend(_cheques(db, day=day, within=within, wanted=wanted))
    items.extend(_disputes(db, day=day, wanted=wanted))
    items.extend(_plans(db, day=day, within=within, wanted=wanted))
    segments_by_code = {
        str(row["code"]): str(row["segment"] or "unassigned")
        for row in fetch_all(db.connection, "SELECT code, segment FROM customers", {})
    }
    for item in items:
        item["segment"] = segments_by_code.get(str(item["customer"]), "unassigned")
    items.sort(key=lambda item: (int(item["due_in_days"]), item["kind"], str(item["customer"])))
    by_kind = []
    for kind in KINDS:
        in_kind = [item for item in items if item["kind"] == kind]
        if not in_kind:
            continue
        by_kind.append(
            {
                "kind": kind,
                "items": len(in_kind),
                "late": sum(1 for item in in_kind if int(item["due_in_days"]) < 0),
                "amount_cents": sum(int(item["amount_cents"]) for item in in_kind),
            }
        )
    by_segment: dict[str, dict[str, Any]] = {}
    for item in items:
        bucket = by_segment.setdefault(
            str(item["segment"]),
            {"segment": str(item["segment"]), "items": 0, "late": 0, "cents": 0},
        )
        bucket["items"] = int(bucket["items"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(item["amount_cents"])
        if int(item["due_in_days"]) < 0:
            bucket["late"] = int(bucket["late"]) + 1
    segments = [
        {
            "segment": bucket["segment"],
            "items": bucket["items"],
            "late": bucket["late"],
            "amount_cents": int(bucket["cents"]),
            "amount": format_cents(int(bucket["cents"])),
        }
        for bucket in sorted(by_segment.values(), key=lambda item: -int(item["cents"]))
    ]
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "within": within,
        "items": items,
        "count": len(items),
        "late": sum(1 for item in items if int(item["due_in_days"]) < 0),
        "amount_cents": sum(int(item["amount_cents"]) for item in items),
        "amount": format_cents(sum(int(item["amount_cents"]) for item in items)),
        "by_kind": by_kind,
        "by_segment": segments,
    }


def _line(
    *,
    kind: str,
    customer: str,
    reference: str,
    due_on: str,
    day: Any,
    amount_cents: int,
    action: str,
) -> dict[str, Any]:
    """One row of the day, with how many days it has been waiting."""
    return {
        "kind": kind,
        "customer": customer,
        "reference": reference,
        "due_on": due_on,
        "due_in_days": days_between(day, parse_date(due_on, field="due_on")),
        "amount_cents": amount_cents,
        "amount": format_cents(amount_cents),
        "action": action,
    }


def _promises(db: Database, *, day: Any, wanted: str | None) -> list[dict[str, Any]]:
    """Promises standing today, late ones first by their own date."""
    rows = fetch_all(
        db.connection,
        """
        SELECT pr.promised_on, pr.amount_cents, v.number AS invoice_number,
               cu.code AS customer_code
        FROM payment_promises pr
        JOIN invoices v ON v.id = pr.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE pr.kept_on IS NULL AND pr.broken_on IS NULL AND v.status <> 'void'
        """,
        {},
    )
    out = []
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        due_in = days_between(day, parse_date(str(row["promised_on"]), field="promised_on"))
        if due_in > 0:
            continue
        out.append(
            _line(
                kind="promise",
                customer=code,
                reference=str(row["invoice_number"]),
                due_on=str(row["promised_on"]),
                day=day,
                amount_cents=int(row["amount_cents"]),
                action="promised money did not arrive: chase it"
                if due_in < 0
                else "promised today",
            )
        )
    return out


def _chases(db: Database, *, day: Any, wanted: str | None) -> list[dict[str, Any]]:
    """Chases somebody scheduled for today or earlier and has not made yet."""
    rows = fetch_all(
        db.connection,
        """
        SELECT c.next_on, c.promise_id, pr.amount_cents, v.number AS invoice_number,
               cu.code AS customer_code
        FROM promise_chases c
        JOIN payment_promises pr ON pr.id = c.promise_id
        JOIN invoices v ON v.id = pr.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE c.next_on IS NOT NULL
          AND pr.kept_on IS NULL AND pr.broken_on IS NULL
          AND c.id = (SELECT MAX(l.id) FROM promise_chases l WHERE l.promise_id = c.promise_id)
        """,
        {},
    )
    out = []
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        due_in = days_between(day, parse_date(str(row["next_on"]), field="next_on"))
        if due_in > 0:
            continue
        out.append(
            _line(
                kind="chase",
                customer=code,
                reference=str(row["invoice_number"]),
                due_on=str(row["next_on"]),
                day=day,
                amount_cents=int(row["amount_cents"]),
                action="a chase was promised for this day",
            )
        )
    return out


def _cheques(db: Database, *, day: Any, within: int, wanted: str | None) -> list[dict[str, Any]]:
    """Paper that can be presented today or inside the window."""
    rows = fetch_all(
        db.connection,
        """
        SELECT ch.due_on, ch.reference, ch.amount_cents, ch.bank, cu.code AS customer_code
        FROM cheques ch
        JOIN customers cu ON cu.id = ch.customer_id
        WHERE ch.status = 'held'
        """,
        {},
    )
    out = []
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        due_in = days_between(day, parse_date(str(row["due_on"]), field="due_on"))
        if due_in > within:
            continue
        out.append(
            _line(
                kind="cheque",
                customer=code,
                reference=str(row["reference"]),
                due_on=str(row["due_on"]),
                day=day,
                amount_cents=int(row["amount_cents"]),
                action="present the cheque" if due_in <= 0 else "cheque falls due this week",
            )
        )
    return out


def _disputes(db: Database, *, day: Any, wanted: str | None) -> list[dict[str, Any]]:
    """Disputes whose promised answer date has arrived."""
    rows = fetch_all(
        db.connection,
        """
        SELECT d.respond_by, d.id, p.amount_cents, cu.code AS customer_code
        FROM disputes d
        JOIN charge_periods p ON p.id = d.period_id
        JOIN bookings b ON b.id = p.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        WHERE d.status = 'open' AND d.respond_by IS NOT NULL
        """,
        {},
    )
    out = []
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        due_in = days_between(day, parse_date(str(row["respond_by"]), field="respond_by"))
        if due_in > 0:
            continue
        out.append(
            _line(
                kind="dispute",
                customer=code,
                reference=f"dispute #{int(row['id'])}",
                due_on=str(row["respond_by"]),
                day=day,
                amount_cents=int(row["amount_cents"]),
                action="the promised answer date has arrived",
            )
        )
    return out


def _plans(db: Database, *, day: Any, within: int, wanted: str | None) -> list[dict[str, Any]]:
    """Parts of kept plans falling due inside the window."""
    rows = fetch_all(
        db.connection,
        """
        SELECT i.due_on, i.amount_cents, v.number AS invoice_number, cu.code AS customer_code
        FROM instalments i
        JOIN instalment_plans p ON p.id = i.plan_id
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE i.settled_on IS NULL AND p.cancelled_on IS NULL AND v.status <> 'void'
        """,
        {},
    )
    out = []
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        due_in = days_between(day, parse_date(str(row["due_on"]), field="due_on"))
        if due_in > within:
            continue
        out.append(
            _line(
                kind="plan",
                customer=code,
                reference=str(row["invoice_number"]),
                due_on=str(row["due_on"]),
                day=day,
                amount_cents=int(row["amount_cents"]),
                action="part of a plan falls due" if due_in > 0 else "plan part is late",
            )
        )
    return out


__all__ = ["KINDS", "worklist"]
