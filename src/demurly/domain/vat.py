"""Output VAT for a window, per month, from the invoices actually issued."""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import parse_date
from demurly.domain.money import format_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def vat_return(
    db: Database, *, start_on: str, end_on: str, customer_code: str | None = None
) -> dict[str, Any]:
    """Output VAT for a period, per month, from the invoices actually issued.

    A credit note reduces the VAT of the month it was issued in, by the share of
    its amount that the invoice it credits carried as tax, and a void invoice
    reduces nothing because it never counted. This is the figure a desk hands its
    accountant, so it is built from the ledger, not from the invoice totals
    alone.
    """
    conn = db.connection
    start = parse_date(start_on, field="start_on")
    end = parse_date(end_on, field="end_on")
    if end < start:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"the VAT window ends before it starts: {start_on}..{end_on}",
            field="end_on",
        )
    months: dict[str, dict[str, int]] = {}
    invoices = _issued_invoices(conn, start, end, months)
    credited = _credit_note_rows(conn, start, end)
    credit_rows = _credit_note_lines(credited, months)
    for bucket in months.values():
        bucket["vat_cents"] -= bucket.get("vat_reversed_cents", 0)
    total = sum(data["vat_cents"] for data in months.values())
    return {
        "window": [start.isoformat(), end.isoformat()],
        "months": [
            {
                "month": month,
                "invoices": data["invoices"],
                "net": format_cents(data["net_cents"]),
                "vat": format_cents(data["vat_cents"]),
                "credited": format_cents(data.get("credited_cents", 0)),
                "vat_reversed": format_cents(data.get("vat_reversed_cents", 0)),
            }
            for month, data in sorted(months.items())
        ],
        "invoices": invoices,
        "credit_notes": credit_rows,
        "total_vat_cents": total,
        "total_vat": format_cents(total),
        "credit_note_count": len(credited),
        "customer": None if customer_code is None else customer_code.strip().upper(),
        "customers": _vat_by_customer(db, start_on=start_on, end_on=end_on),
        "segments": _vat_by_segment(db, start_on=start_on, end_on=end_on),
    }


def _vat_by_segment(db: Database, *, start_on: str, end_on: str) -> list[dict[str, Any]]:
    """Output VAT per customer segment in the window.

    The accountant files one return, but a manager arguing about a trade wants to
    know what the tax on it came to, and a segment with no VAT number in it is a
    setup problem worth seeing before the filing rather than after.
    """
    from demurly.domain.segments import roll_up, segment_map

    rows = _vat_by_customer(db, start_on=start_on, end_on=end_on)
    rolled = roll_up(
        [{"customer": row["customer"], "vat_cents": row["vat_cents"]} for row in rows],
        segments=segment_map(db),
        cents_keys=("vat_cents",),
        count_key="invoices",
    )
    missing = {
        row["segment"]: sum(
            1
            for item in rows
            if item["vat_number"] == "" and segment_map(db).get(item["customer"]) == row["segment"]
        )
        for row in rolled
    }
    for row in rolled:
        row["without_vat_number"] = missing.get(row["segment"], 0)
    rolled.sort(key=lambda row: -int(row["vat_cents"]))
    return rolled


def _vat_by_customer(db: Database, *, start_on: str, end_on: str) -> list[dict[str, Any]]:
    """Output VAT per customer in the window, which is what an EC sales list needs."""
    rows = db.connection.execute(
        """
        SELECT cu.code AS customer_code, cu.vat_number,
               count(*) AS invoices,
               sum(v.total_cents - v.vat_cents) AS net_cents,
               sum(v.vat_cents) AS vat_cents
        FROM invoices v
        JOIN customers cu ON cu.id = v.customer_id
        WHERE v.status <> 'void' AND v.issued_on BETWEEN :start AND :end
        GROUP BY cu.code, cu.vat_number
        ORDER BY vat_cents DESC
        """,
        {"start": start_on, "end": end_on},
    ).fetchall()
    return [
        {
            "customer": row["customer_code"],
            "vat_number": row["vat_number"] or "",
            "invoices": int(row["invoices"]),
            "net": format_cents(int(row["net_cents"] or 0)),
            "vat": format_cents(int(row["vat_cents"] or 0)),
            "vat_cents": int(row["vat_cents"] or 0),
        }
        for row in rows
    ]


def _empty_month() -> dict[str, int]:
    """The four figures a month starts with."""
    return {"invoices": 0, "net_cents": 0, "vat_cents": 0, "credited_cents": 0}


def _issued_invoices(
    conn: Any, start: Any, end: Any, months: dict[str, dict[str, int]]
) -> list[dict[str, Any]]:
    """Every live invoice in the window, and the month each one adds to."""
    rows = conn.execute(
        """
        SELECT v.id, v.number, v.issued_on, v.vat_cents, v.total_cents,
               v.subtotal_cents, v.discount_cents, cu.code AS customer_code,
               cu.vat_number
        FROM invoices v
        JOIN customers cu ON cu.id = v.customer_id
        WHERE v.status <> 'void' AND v.issued_on BETWEEN :start AND :end
        ORDER BY v.issued_on, v.number
        """,
        {"start": start.isoformat(), "end": end.isoformat()},
    ).fetchall()
    invoices = []
    for row in rows:
        bucket = months.setdefault(str(row["issued_on"])[:7], _empty_month())
        bucket["invoices"] += 1
        bucket["net_cents"] += int(row["subtotal_cents"]) - int(row["discount_cents"])
        bucket["vat_cents"] += int(row["vat_cents"])
        invoices.append(
            {
                "number": row["number"],
                "customer": row["customer_code"],
                "vat_number": row["vat_number"],
                "kind": "invoice",
                "issued_on": row["issued_on"],
                "net": format_cents(int(row["subtotal_cents"]) - int(row["discount_cents"])),
                "vat": format_cents(int(row["vat_cents"])),
                "total": format_cents(int(row["total_cents"])),
            }
        )
    return invoices


def _credit_note_rows(conn: Any, start: Any, end: Any) -> list[Any]:
    """The credit notes in the window that still count against their month."""
    rows: list[Any] = conn.execute(
        """
        SELECT substr(n.issued_on, 1, 7) AS month, n.amount_cents, v.total_cents, v.vat_cents,
               n.issued_on, v.number AS invoice_number, cu.code AS customer_code,
               cu.vat_number
        FROM credit_notes n
        JOIN customers cu ON cu.id = v.customer_id
        JOIN invoices v ON v.id = n.invoice_id
        WHERE n.issued_on BETWEEN :start AND :end
          AND v.status <> 'void'
          AND (n.reversed_on IS NULL OR n.reversed_on > :end)
        ORDER BY n.issued_on
        """,
        {"start": start.isoformat(), "end": end.isoformat()},
    ).fetchall()
    return rows


def _credit_note_lines(
    credited: list[Any], months: dict[str, dict[str, int]]
) -> list[dict[str, Any]]:
    """Each credit note as a negative line, and the VAT it takes off its month."""
    credit_rows = []
    for row in credited:
        amount = int(row["amount_cents"])
        reversed_cents = _vat_share(amount, int(row["vat_cents"]), int(row["total_cents"]))
        credit_rows.append(
            {
                "kind": "credit_note",
                "number": row["invoice_number"],
                "customer": row["customer_code"],
                "vat_number": row["vat_number"],
                "issued_on": row["issued_on"],
                "net": format_cents(-(amount - reversed_cents)),
                "vat": format_cents(-reversed_cents),
                "total": format_cents(-amount),
            }
        )
        bucket = months.setdefault(str(row["month"]), _empty_month())
        bucket["credited_cents"] = bucket.get("credited_cents", 0) + amount
        bucket["vat_reversed_cents"] = bucket.get("vat_reversed_cents", 0) + reversed_cents
    return credit_rows


def _vat_share(amount_cents: int, vat_cents: int, total_cents: int) -> int:
    """The tax inside a credited amount, at the rate the invoice was taxed at."""
    if total_cents <= 0 or vat_cents <= 0:
        return 0
    return round(amount_cents * vat_cents / total_cents)
