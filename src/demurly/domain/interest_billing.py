"""Raising an invoice for the interest a late payer has accrued.

The report tells a desk what the delay is worth; this turns that figure into a
document the customer can be asked to pay. Interest is billed as its own invoice,
one line per overdue invoice, never mixed into a demurrage invoice: a customer
disputing a demurrage charge must not be able to hold the interest up with it,
and the accountant can point at exactly which late invoices the charge is for.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import add_days, format_date, parse_date
from demurly.domain.identifiers import require_text
from demurly.domain.interest import _contracted_rates, late_interest
from demurly.domain.invoice_pricing import _require_credit
from demurly.domain.invoices import next_invoice_number
from demurly.domain.money import cents_of, format_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, billing, invoice_balances, organisation
from demurly.store.db import Database

INTEREST_KIND = "interest"


def charge_interest(
    db: Database,
    *,
    actor: str,
    as_of: str,
    annual_rate_bp: int | None = None,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """Bill every customer's accrued interest as at ``as_of``, or just one customer's.

    With no rate the customer's own agreed rate applies, and a customer whose rate
    is zero is skipped: a contract that charges no interest is not a contract with
    a zero bill waiting for it.
    """
    from demurly.domain.dates import event_date

    event_date(as_of, field="as_of")
    if annual_rate_bp is None and not any(_contracted_rates(db).values()):
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            "no customer carries an interest rate; pass --rate or set one on the customer",
            field="rate",
        )
    report = late_interest(db, as_of=as_of, annual_rate_bp=annual_rate_bp)
    wanted = None if customer_code is None else require_text(customer_code, field="customer")
    by_customer: dict[str, list[dict[str, Any]]] = {}
    for row in report["invoices"]:
        if wanted is not None and row["customer"] != wanted.upper():
            continue
        by_customer.setdefault(row["customer"], []).append(row)
    if wanted is not None and not by_customer:
        raise DemurlyError(
            ErrorCode.NOTHING_TO_INVOICE,
            f"{wanted} has no overdue invoice to charge interest on at {report['as_of']}",
            field="customer",
        )
    raised = []
    refused: list[dict[str, Any]] = []
    first_refusal: DemurlyError | None = None
    with db.transaction() as conn:
        for code, rows in sorted(by_customer.items()):
            customer = organisation.get_customer(conn, code)
            if annual_rate_bp is None and int(customer["interest_bp"]) <= 0:
                continue
            try:
                raised.append(_raise(conn, actor=actor, code=code, rows=rows, report=report))
            except DemurlyError as error:
                # One customer's refusal is a line on the clerk's list, not a
                # reason to leave every other customer's interest unbilled.
                if first_refusal is None:
                    first_refusal = error
                refused.append({"customer": code, "code": error.code.code, "detail": error.detail})
    if not raised and first_refusal is not None:
        # Nothing was billed at all: say why in the ledger's own words rather
        # than reporting an empty run as a success.
        raise first_refusal
    return {
        "as_of": report["as_of"],
        "rate": report["rate"],
        "invoices": raised,
        "refused": refused,
        "total_interest": format_cents(sum(item["interest_cents"] for item in raised)),
    }


def preview_interest(
    db: Database,
    *,
    as_of: str,
    annual_rate_bp: int | None = None,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """What a run would charge today, without writing an invoice.

    Same decisions as a real run: the same rate resolution, the same per-invoice
    deduction of what was already billed, and the same refusals. A desk can hand
    the figure to a customer before it becomes a document.
    """
    report = late_interest(db, as_of=as_of, annual_rate_bp=annual_rate_bp)
    wanted = None if customer_code is None else require_text(customer_code, field="customer")
    by_customer: dict[str, list[dict[str, Any]]] = {}
    for row in report["invoices"]:
        if wanted is not None and row["customer"] != wanted.upper():
            continue
        by_customer.setdefault(row["customer"], []).append(row)
    would: list[dict[str, Any]] = []
    refused: list[dict[str, Any]] = []
    conn = db.connection
    for code, rows in sorted(by_customer.items()):
        customer = organisation.get_customer(conn, code)
        if annual_rate_bp is None and int(customer["interest_bp"]) <= 0:
            continue
        try:
            plan = _plan(conn, customer, rows=rows, report=report)
        except DemurlyError as error:
            refused.append({"customer": code, "code": error.code.code, "detail": error.detail})
            continue
        would.append(
            {
                "customer": code,
                "invoices": len(plan["lines"]),
                "interest_cents": plan["net"],
                "interest": format_cents(plan["net"]),
                "vat": format_cents(plan["vat"]),
                "total": format_cents(plan["total"]),
            }
        )
    return {
        "as_of": report["as_of"],
        "rate": report["rate"],
        "preview": True,
        "invoices": would,
        "refused": refused,
        "total_interest": format_cents(sum(int(item["interest_cents"]) for item in would)),
    }


def _billed_per_invoice(conn: Any, *, customer_id: int, as_of: str) -> dict[int, int]:
    """Interest already billed against each invoice, from the lines that say so."""
    rows = conn.execute(
        """
        SELECT l.source_invoice_id AS source, COALESCE(sum(l.amount_cents), 0) AS billed
        FROM invoice_lines l
        JOIN invoices i ON i.id = l.invoice_id
        WHERE i.customer_id = :customer AND i.kind = :kind AND i.status <> 'void'
          AND coalesce(i.interest_through,i.issued_on) <= :as_of
          AND l.source_invoice_id IS NOT NULL
        GROUP BY l.source_invoice_id
        """,
        {"customer": customer_id, "kind": INTEREST_KIND, "as_of": as_of},
    ).fetchall()
    return {int(row["source"]): int(row["billed"]) for row in rows}


def _unbilled_rows(rows: list[dict[str, Any]], billed: dict[int, int]) -> list[dict[str, Any]]:
    """Charge only the interest that has not been billed against that invoice yet.

    Interest is billed as it accrues, so a run today charges the difference
    between what each invoice now owes and what an earlier run already charged
    for that same invoice. The deduction is per invoice on purpose: a customer
    total would move one invoice's billed interest onto another once the first
    one was paid and dropped out of the report.
    """
    unbilled: list[dict[str, Any]] = []
    for row in rows:
        amount = cents_of(str(row["interest"]))
        remaining = amount - billed.get(int(row["invoice_id"]), 0)
        if remaining <= 0:
            continue
        unbilled.append({**row, "interest": format_cents(remaining)})
    return unbilled


def _raise(
    conn: Any, *, actor: str, code: str, rows: list[dict[str, Any]], report: dict[str, Any]
) -> dict[str, Any]:
    """Raise one interest invoice for a customer, or refuse with the reason."""
    customer = organisation.get_customer(conn, code)
    day = report["as_of"]
    plan = _plan(conn, customer, rows=rows, report=report)
    lines = plan["lines"]
    for line in lines:
        if conn.execute(
            """SELECT 1 FROM archived_lines l JOIN invoices v ON v.id=l.invoice_id
            WHERE v.kind='interest' AND l.source_invoice_id=? AND v.voided_on>?""",
            (line["source_invoice_id"], day),
        ).fetchone():
            from demurly.store.db import utc_now

            day = utc_now()[:10]
    net = plan["net"]
    vat = plan["vat"]
    total = plan["total"]
    number = next_invoice_number(conn, day)
    invoice_id = _store_interest_invoice(
        conn, customer=customer, number=number, day=day, net=net, vat=vat, total=total
    )
    conn.execute("UPDATE invoices SET interest_through=? WHERE id=?", (report["as_of"], invoice_id))
    for line in lines:
        billing.insert_line(
            conn,
            invoice_id=invoice_id,
            period_id=None,
            description=str(line["description"]),
            quantity_days=int(line["quantity_days"]),
            unit_cents=int(line["unit_cents"]),
            amount_cents=int(line["amount_cents"]),
            source_invoice_id=int(line["source_invoice_id"]),
        )
    audit.record(
        conn,
        actor=actor,
        action="invoice.interest_charged",
        entity="invoice",
        entity_id=invoice_id,
        detail={
            "number": number,
            "customer": code,
            "rate": report["rate"],
            "as_of": report["as_of"],
            "issued_on": day,
            "invoices": [row["number"] for row in rows],
            "interest_cents": net,
        },
    )
    return {
        "number": number,
        "customer": code,
        "invoices": len(lines),
        "interest_cents": net,
        "interest": format_cents(net),
        "vat": format_cents(vat),
        "total": format_cents(total),
    }


def _plan(
    conn: Any, customer: dict[str, Any], *, rows: list[dict[str, Any]], report: dict[str, Any]
) -> dict[str, Any]:
    """The lines, net, VAT and total one customer's interest comes to, or the refusal.

    Shared by the run and the preview so the figure a desk is shown is the figure
    that gets written.
    """
    code = str(customer["code"])
    day = report["as_of"]
    _refuse_second_run(conn, customer, code=code, day=day)
    billed = _billed_per_invoice(conn, customer_id=int(customer["id"]), as_of=day)
    unbilled = _unbilled_rows(rows, billed)
    lines = _interest_lines(unbilled, report=report)
    net = sum(int(line["amount_cents"]) for line in lines)
    if net <= 0:
        raise DemurlyError(
            ErrorCode.NOTHING_TO_INVOICE,
            f"the interest due from {code} at {day} rounds to nothing",
            field="customer",
        )
    vat = 0
    total = net + vat
    _require_credit(customer, total, conn)
    return {"lines": lines, "net": net, "vat": vat, "total": total}


def _refuse_second_run(conn: Any, customer: dict[str, Any], *, code: str, day: str) -> None:
    """Refuse a second interest invoice for the same customer on the same day."""
    existing = invoice_balances.invoice_of_kind_on(
        conn, customer_id=int(customer["id"]), kind=INTEREST_KIND, issued_on=day
    )
    if existing is not None:
        raise DemurlyError(
            ErrorCode.DUPLICATE,
            f"{code} already carries interest invoice {existing['number']} for {day}",
            field="customer",
        )


def _interest_lines(rows: list[dict[str, Any]], *, report: dict[str, Any]) -> list[dict[str, Any]]:
    """One line per source invoice, naming the days and the rate it was charged at."""
    return [
        {
            "description": (
                f"Interest on {row['number']} for {row['days_late']} days at {report['rate']}"
            ),
            "quantity_days": 1,
            "unit_cents": cents_of(str(row["interest"])),
            "amount_cents": cents_of(str(row["interest"])),
            "source_invoice_id": int(row["invoice_id"]),
        }
        for row in rows
    ]


def _store_interest_invoice(
    conn: Any,
    *,
    customer: dict[str, Any],
    number: str,
    day: str,
    net: int,
    vat: int,
    total: int,
) -> int:
    """Store the interest invoice header and answer its id."""
    due_on = format_date(
        add_days(parse_date(day, field="as_of"), int(customer["payment_terms_days"]))
    )
    return billing.create_invoice(
        conn,
        number=number,
        customer_id=int(customer["id"]),
        issued_on=day,
        due_on=due_on,
        subtotal_cents=net,
        discount_cents=0,
        vat_cents=vat,
        total_cents=total,
        kind=INTEREST_KIND,
    )
