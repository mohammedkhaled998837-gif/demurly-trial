"""The month-end invoice run: every customer with periods waiting, in one pass."""

from __future__ import annotations

from typing import Any

from demurly.domain.interest_billing import charge_interest
from demurly.domain.invoices import create_invoice
from demurly.specs.enums import PeriodStatus
from demurly.specs.errors import DemurlyError
from demurly.store import organisation
from demurly.store.db import Database


def invoice_run(
    db: Database,
    *,
    actor: str,
    issued_on: str,
    customer_code: str | None = None,
    interest_rate_bp: int | None = None,
    bill_interest: bool = False,
) -> dict[str, Any]:
    """Invoice every customer that has billable periods waiting, one at a time.

    A month-end run over fifty shippers should not stop at the first refusal: the
    invoices that can be raised are raised, and the ones that cannot come back
    with the code that says why, so the clerk works a list instead of retrying.

    With an interest rate, or with ``bill_interest``, the run also bills the
    interest accrued to that day for the same customers, so month end is one
    command rather than two passes over the same list. Without a rate the rate
    each contract carries applies.
    """
    from demurly.domain.dates import event_date

    event_date(issued_on, field="issued_on")
    conn = db.connection
    if customer_code is not None:
        codes = [organisation.get_customer(conn, customer_code)["code"]]
    else:
        codes = [
            str(row["code"])
            for row in conn.execute(
                """
                SELECT DISTINCT cu.code
                FROM charge_periods p
                JOIN bookings b ON b.id = p.booking_id
                JOIN customers cu ON cu.id = b.customer_id
                WHERE p.status = :status AND p.end_on<=:issued
                  AND p.id NOT IN (SELECT period_id FROM invoice_lines
                                   WHERE period_id IS NOT NULL)
                ORDER BY cu.code
                """,
                {"status": PeriodStatus.CLOSED.value, "issued": issued_on},
            ).fetchall()
        ]
    raised: list[dict[str, Any]] = []
    refused: list[dict[str, Any]] = []
    for code in codes:
        try:
            invoice = create_invoice(
                db, actor=actor, customer_code=code, issued_on=issued_on, billing_run=True
            )
        except DemurlyError as error:
            refused.append({"customer": code, "code": error.code.code, "detail": error.detail})
            continue
        raised.append(
            {
                "customer": code,
                "number": invoice.invoice["number"],
                "issued_on": invoice.invoice["issued_on"],
                "total_cents": int(invoice.invoice["total_cents"]),
            }
        )
    payload: dict[str, Any] = {
        "issued_on": issued_on,
        "raised": raised,
        "refused": refused,
        "total_cents": sum(item["total_cents"] for item in raised),
    }
    if bill_interest or interest_rate_bp is not None:
        payload["interest"] = charge_interest(
            db,
            actor=actor,
            as_of=issued_on,
            annual_rate_bp=interest_rate_bp,
            customer_code=customer_code,
        )
    return payload
