"""CSV out: periods, statements and the invoice register for accounting."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from demurly.domain.csv_rows import writer as csv_writer
from demurly.domain.money import format_cents
from demurly.store import periods
from demurly.store.db import Database

AGEING_COLUMNS = ("customer", "current", "1-30", "31-60", "61-90", "90+", "total")

SEGMENT_AGEING_COLUMNS = ("segment", "current", "1-30", "31-60", "61-90", "90+", "total")

ACCOUNT_AGEING_COLUMNS = ("customer_code", "current", "1-30", "31-60", "61-90", "90+", "total")

PROVISION_COLUMNS = ("bucket", "invoices", "balance", "rate_pct", "provision")

COLLECTION_COLUMNS = (
    "month",
    "billed",
    "collected",
    "written_off",
    "promised",
    "promises_kept",
    "promises_broken",
    "collection_pct",
)

DSO_COLUMNS = ("customer", "billed", "outstanding", "dso_days")

DSO_TREND_COLUMNS = ("month", "as_of", "billed", "outstanding", "dso_days")

INTEREST_COLUMNS = ("customer", "accrued", "billed", "unbilled")

PERIOD_EXPORT_COLUMNS = (
    "period_id",
    "container",
    "type",
    "booking",
    "customer",
    "carrier",
    "priced_by",
    "charge_kind",
    "start_on",
    "end_on",
    "elapsed_days",
    "free_days",
    "billable_days",
    "amount",
    "status",
)

INVOICE_EXPORT_COLUMNS = (
    "number",
    "customer",
    "vat_number",
    "kind",
    "issued_on",
    "due_on",
    "status",
    "net",
    "vat",
    "total",
    "paid",
    "credited",
    "written_off",
    "outstanding",
)


def export_periods(db: Database, *, path: Path, customer_code: str | None = None) -> dict[str, Any]:
    """Write every charge period, or one customer's, as a CSV for accounting."""
    from demurly.domain.money import format_cents

    rows = periods.list_periods(db.connection, customer_code=customer_code, limit=100_000)
    with csv_writer(path, PERIOD_EXPORT_COLUMNS) as writer:
        for row in rows:
            writer.writerow(
                {
                    "period_id": row["id"],
                    "container": row["container_number"],
                    "type": row["type_code"],
                    "booking": row["booking_code"],
                    "customer": row["customer_code"],
                    "carrier": row["carrier_code"],
                    "priced_by": (
                        "negotiated" if row["customer_tariff_id"] is not None else "published"
                    ),
                    "charge_kind": row["charge_kind"],
                    "start_on": row["start_on"],
                    "end_on": row["end_on"],
                    "elapsed_days": row["elapsed_days"],
                    "free_days": row["free_days"],
                    "billable_days": row["billable_days"],
                    "amount": format_cents(int(row["amount_cents"])),
                    "status": row["status"],
                }
            )
    return {"path": str(path), "rows": len(rows), "customer": customer_code}


def export_ageing(
    db: Database,
    *,
    path: Path,
    as_of: str,
    customer_code: str | None = None,
    by_segment: bool = False,
) -> dict[str, Any]:
    """Write the receivable ageing as a CSV an accountant can work the phone from.

    With ``by_segment`` the file is the rollup rather than the accounts: a credit
    meeting argues about a trade, and the accounts belong to whoever is chasing.
    """
    from demurly.domain.receivables import ageing

    payload = ageing(db, as_of=as_of, customer_code=customer_code)
    columns: tuple[str, ...]
    rows: list[dict[str, Any]]
    if by_segment:
        columns = SEGMENT_AGEING_COLUMNS
        rows = list(payload["segments"])
    else:
        columns = ACCOUNT_AGEING_COLUMNS
        rows = list(payload["customers"])
    with csv_writer(path, columns) as writer:
        for row in rows:
            writer.writerow({column: row[column] for column in columns})
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "rows": len(rows),
        "by_segment": by_segment,
        "total": format_cents(sum(int(row["total_cents"]) for row in rows)),
    }


def export_provision(
    db: Database,
    *,
    path: Path,
    as_of: str,
    customer_code: str | None = None,
    rates: str | None = None,
) -> dict[str, Any]:
    """Write the provision table as a CSV for the year-end file."""
    from demurly.domain.provision import parse_rates, provision

    payload = provision(
        db,
        as_of=as_of,
        customer_code=customer_code,
        rates=None if rates is None else parse_rates(rates),
    )
    with csv_writer(path, PROVISION_COLUMNS) as writer:
        for row in payload["buckets"]:
            writer.writerow({column: row[column] for column in PROVISION_COLUMNS})
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "customer": payload["customer"],
        "rows": len(payload["buckets"]),
        "provision": payload["provision"],
    }


def export_collections(
    db: Database, *, path: Path, as_of: str, months: int = 6, customer_code: str | None = None
) -> dict[str, Any]:
    """Write the month-by-month collection table as a CSV for the board pack."""
    from demurly.domain.collections import collections

    payload = collections(db, as_of=as_of, months=months, customer_code=customer_code)
    with csv_writer(path, COLLECTION_COLUMNS) as writer:
        for row in payload["rows"]:
            writer.writerow({column: row[column] for column in COLLECTION_COLUMNS})
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "customer": payload["customer"],
        "rows": len(payload["rows"]),
        "collection_pct": payload["collection_pct"],
    }


def export_interest(
    db: Database,
    *,
    path: Path,
    as_of: str,
    rate: str | None = None,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """Write the per-customer interest table as a CSV for the month-end pack."""
    from demurly.domain.interest import late_interest
    from demurly.domain.money import parse_basis_points

    payload = late_interest(
        db,
        as_of=as_of,
        annual_rate_bp=None if rate is None else parse_basis_points(rate, field="rate"),
        customer_code=customer_code,
    )
    with csv_writer(path, INTEREST_COLUMNS) as writer:
        for row in payload["customers"]:
            writer.writerow({column: row[column] for column in INTEREST_COLUMNS})
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "customer": payload["customer"],
        "rows": len(payload["customers"]),
        "total_interest": payload["total_interest"],
    }


def export_dso(
    db: Database,
    *,
    path: Path,
    as_of: str,
    days: int = 90,
    customer_code: str | None = None,
    trend_months: int = 0,
) -> dict[str, Any]:
    """Write the days-sales-outstanding table, or its monthly series, as CSV."""
    from demurly.domain.dso import dso, dso_trend

    if trend_months:
        trend = dso_trend(
            db, as_of=as_of, months=trend_months, days=days, customer_code=customer_code
        )
        with csv_writer(path, DSO_TREND_COLUMNS) as writer:
            for row in trend["points"]:
                writer.writerow({column: row[column] for column in DSO_TREND_COLUMNS})
        return {
            "path": str(path),
            "as_of": trend["as_of"],
            "customer": trend["customer"],
            "rows": len(trend["points"]),
            "dso_days": trend["points"][-1]["dso_days"] if trend["points"] else None,
        }
    payload = dso(db, as_of=as_of, days=days, customer_code=customer_code)
    with csv_writer(path, DSO_COLUMNS) as writer:
        for row in payload["customers"]:
            writer.writerow({column: row[column] for column in DSO_COLUMNS})
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "customer": payload["customer"],
        "rows": len(payload["customers"]),
        "dso_days": payload["dso_days"],
    }


def export_invoices(
    db: Database, *, path: Path, customer_code: str | None = None
) -> dict[str, Any]:
    """Write the invoice register as a CSV an accountant can post from.

    Every settlement column is on the row, so a reader can reconcile an invoice
    without opening the ledger: what was billed, what came in, what was credited,
    what was given up, and what is still owed.
    """
    from demurly.domain.money import format_cents
    from demurly.store import billing, invoice_balances, organisation, receipts

    conn = db.connection
    customer = None if customer_code is None else organisation.get_customer(conn, customer_code)
    rows = billing.list_invoices(
        conn, customer_code=None if customer is None else str(customer["code"])
    )
    written = 0
    with csv_writer(path, INVOICE_EXPORT_COLUMNS) as writer:
        for row in rows:
            invoice_id = int(row["id"])
            paid = invoice_balances.paid_cents(conn, invoice_id)
            credited = receipts.credited_cents(conn, invoice_id)
            written_off = receipts.written_off_cents(conn, invoice_id)
            total = int(row["total_cents"])
            writer.writerow(
                {
                    "number": row["number"],
                    "customer": row["customer_code"],
                    "vat_number": row["vat_number"],
                    "kind": row["kind"],
                    "issued_on": row["issued_on"],
                    "due_on": row["due_on"],
                    "status": row["status"],
                    "net": format_cents(int(row["subtotal_cents"]) - int(row["discount_cents"])),
                    "vat": format_cents(int(row["vat_cents"])),
                    "total": format_cents(total),
                    "paid": format_cents(paid),
                    "credited": format_cents(credited),
                    "written_off": format_cents(written_off),
                    "outstanding": format_cents(total - paid - credited - written_off),
                }
            )
            written += 1
    return {"path": str(path), "rows": written, "customer": customer_code}
