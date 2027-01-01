"""Output VAT from signed documents, grouped on each document's own day."""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import parse_date
from demurly.domain.money import format_cents
from demurly.domain.segments import roll_up, segment_map
from demurly.store.db import Database
from demurly.store.money_days import SALES, movements


def vat_return(
    db: Database, *, start_on: str, end_on: str, customer_code: str | None = None
) -> dict[str, Any]:
    start = parse_date(start_on, field="start_on").isoformat()
    end = parse_date(end_on, field="end_on").isoformat()
    rows = movements(db.connection, start=start, end=end, customer=customer_code)
    months: dict[str, dict[str, int]] = {}
    customers: dict[tuple[str, str], dict[str, int]] = {}
    bills: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    for r in rows:
        kind = r["event"]
        if kind not in SALES:
            continue
        issued = kind == "invoice"
        tax = r["tax"]
        net = r["cents"] - tax
        bucket = months.setdefault(
            r["day"][:7], dict.fromkeys(("invoices", "net", "vat", "credited", "vat_reversed"), 0)
        )
        bucket["invoices"] += int(issued)
        bucket["net"] += net
        bucket["vat"] += tax
        if not issued:
            bucket["credited"] -= r["cents"]
            bucket["vat_reversed"] -= tax
        account = customers.setdefault(
            (r["customer"], r["vat_number"] or ""), dict.fromkeys(("invoices", "net", "vat"), 0)
        )
        account["invoices"] += int(issued)
        account["net"] += net
        account["vat"] += tax
        (bills if issued else notes).append(
            {
                "kind": kind,
                "number": r["number"],
                "customer": r["customer"],
                "vat_number": r["vat_number"],
                "issued_on": r["day"],
                "net": format_cents(net),
                "vat": format_cents(tax),
                "total": format_cents(r["cents"]),
            }
        )
    total = sum(m["vat"] for m in months.values())
    accounts: list[dict[str, Any]] = [
        {
            "customer": code,
            "vat_number": number,
            "invoices": data["invoices"],
            "net": format_cents(data["net"]),
            "vat_cents": data["vat"],
            "vat": format_cents(data["vat"]),
        }
        for (code, number), data in customers.items()
    ]
    accounts.sort(key=lambda a: -int(a["vat_cents"]))
    mapping = segment_map(db)
    segments = roll_up(accounts, segments=mapping, cents_keys=("vat_cents",), count_key="invoices")
    for segment in segments:
        segment["without_vat_number"] = sum(
            1
            for a in accounts
            if not a["vat_number"] and mapping[a["customer"]] == segment["segment"]
        )
    return {
        "window": [start, end],
        "months": [
            {
                "month": key,
                "invoices": m["invoices"],
                **{k: format_cents(m[k]) for k in ("net", "vat", "credited", "vat_reversed")},
            }
            for key, m in sorted(months.items())
        ],
        "invoices": bills,
        "credit_notes": notes,
        "total_vat_cents": total,
        "total_vat": format_cents(total),
        "credit_note_count": sum(n["kind"] == "credit_note" for n in notes),
        "customer": customer_code.strip().upper() if customer_code else None,
        "customers": accounts,
        "segments": segments,
    }
