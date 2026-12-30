"""One customer's statement: what is open, what is due, and the window it sits in."""

from __future__ import annotations

from datetime import date
from typing import Any

from demurly.domain.balances import outstanding_cents, terms_as_of
from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.held import held
from demurly.domain.money import format_cents
from demurly.specs.enums import InvoiceStatus
from demurly.store.db import Database


def statement(
    db: Database,
    *,
    customer_code: str,
    as_of: str,
    start_on: str | None = None,
    end_on: str | None = None,
) -> dict[str, Any]:
    """One customer's invoices with their days past due.

    With a window the statement covers every invoice issued in it, settled ones
    included, because a customer asking for a quarter wants the quarter and not
    only what happens to be open today. Without one it is the open account.
    """
    from demurly.store import billing, organisation

    conn = db.connection
    customer = organisation.get_customer(conn, customer_code)
    day = parse_date(as_of, field="as_of")
    window = None
    if start_on is not None or end_on is not None:
        window = (
            parse_date(start_on, field="start_on") if start_on else date.min,
            parse_date(end_on, field="end_on") if end_on else date.max,
        )
    invoices = []
    buckets: dict[str, int] = {}
    outstanding_total = 0
    rows = billing.list_invoices(conn, customer_code=str(customer["code"]))
    for row in rows:
        if row["status"] == InvoiceStatus.VOID.value:
            continue
        issued = parse_date(row["issued_on"], field="issued_on")
        if window is not None and not (window[0] <= issued <= window[1]):
            continue
        if window is None and issued > day:
            continue
        terms = terms_as_of(conn, int(row["id"]), as_of=day.isoformat())
        paid = terms["paid_cents"]
        credited = terms["credited_cents"]
        outstanding = outstanding_cents(terms)
        if window is None and outstanding <= 0:
            # The open account is what is still owed on the date asked about;
            # a settled or written-off invoice belongs to the windowed statement.
            continue
        net = terms["total_cents"] - int(row["vat_cents"])
        invoices.append(
            {
                "number": row["number"],
                "issued_on": row["issued_on"],
                "due_on": row["due_on"],
                "net": format_cents(net),
                "vat": format_cents(int(row["vat_cents"])),
                "total": format_cents(terms["total_cents"]),
                "paid": format_cents(paid),
                "credited": format_cents(credited),
                "written_off": format_cents(terms["written_off_cents"]),
                "outstanding": format_cents(outstanding),
                "days_late": days_between(parse_date(row["due_on"], field="due_on"), day),
                "settled": outstanding <= 0,
            }
        )
        outstanding_total += outstanding
        late = max(0, days_between(parse_date(row["due_on"], field="due_on"), day))
        age_label = _age_label(late)
        buckets[age_label] = buckets.get(age_label, 0) + outstanding
    credit = _credit_held(conn, int(customer["id"]))
    hold = _standing_hold(conn, int(customer["id"]), day.isoformat())
    from demurly.domain.segment_policies import policy_for

    policy = policy_for(conn, str(customer["segment"] or ""))
    frozen = held(db, as_of=day.isoformat(), customer_code=str(customer["code"]))
    promised = _standing_promises(conn, customer_code=str(customer["code"]), day=day)
    plans = _plans_for(db, customer_code=str(customer["code"]), day=day.isoformat())
    cheques = _cheques_for(db, customer_code=str(customer["code"]), day=day.isoformat())
    plan_by_invoice = {plan["invoice"]: plan["plan_id"] for plan in plans}
    for invoice in invoices:
        invoice["plan"] = plan_by_invoice.get(str(invoice["number"]))
    return {
        "customer_code": customer["code"],
        "as_of": format_date(day),
        "window": None if window is None else [window[0].isoformat(), window[1].isoformat()],
        "outstanding_cents": outstanding_total,
        "outstanding": format_cents(outstanding_total),
        # The customer's own ageing, so a statement answers "how late am I" without
        # the controller opening the whole book's ageing report beside it.
        "ageing": [
            {"bucket": label, "amount": format_cents(buckets.get(label, 0))} for label in AGE_LABELS
        ],
        # What the desk expects to lose on this account, on the same bands: a
        # customer asking for terms is asking about this number whether or not
        # anyone says it out loud.
        "provision_cents": _provision_for(buckets),
        "provision": format_cents(_provision_for(buckets)),
        # Money the customer is holding with the desk is theirs, so the statement
        # shows it beside what they owe rather than quietly netting it off.
        "credit_cents": credit,
        "credit": format_cents(credit),
        # Money a dispute has frozen is neither owed nor paid, so a statement that
        # left it out would read as a smaller account than the desk is carrying.
        "disputed_cents": frozen["held_cents"],
        "disputed": frozen["held"],
        "disputed_periods": len(frozen["disputes"]),
        # A promise is not money, but a statement that ignores it makes a customer
        # look later than they have told the desk they will be.
        "promised_cents": sum(int(item["amount_cents"]) for item in promised),
        "promised": format_cents(sum(int(item["amount_cents"]) for item in promised)),
        "promises": promised,
        # A stopped account explains itself on the statement: a customer asking why
        # an order was refused should read the reason here, not hear it second hand.
        "segment": str(customer["segment"] or ""),
        "policy_terms": None if policy is None else int(policy["payment_terms_days"]),
        # A customer paying in parts wants the statement to say so: the plan is the
        # agreement, and a statement that ignored it would show the whole balance
        # as late on a date both sides already moved.
        "cheques": cheques,
        "cheques_held": format_cents(sum(int(row["amount_cents"]) for row in cheques)),
        "cheques_held_cents": sum(int(row["amount_cents"]) for row in cheques),
        "plans": plans,
        "plan_parts_left": sum(int(plan["parts_left"]) for plan in plans),
        "on_plan_cents": sum(
            int(part["amount_cents"])
            for plan in plans
            for part in plan["parts"]
            if part["settled_on"] is None
        ),
        "on_plan": format_cents(
            sum(
                int(part["amount_cents"])
                for plan in plans
                for part in plan["parts"]
                if part["settled_on"] is None
            )
        ),
        "held_account": hold["held"],
        "hold_since": hold["since"],
        "hold_reason": hold["reason"],
        "invoices": invoices,
    }


AGE_LABELS = ("current", "0-30", "31-60", "61-90", "90+")


def _cheques_for(db: Any, *, customer_code: str, day: str) -> list[dict[str, Any]]:
    """The cheques still in the drawer on the day the statement is read."""
    from demurly.domain.cheques import cheque_register

    return list(
        cheque_register(db, as_of=day, customer_code=customer_code, status="held")["cheques"]
    )


def _plans_for(db: Any, *, customer_code: str, day: str) -> list[dict[str, Any]]:
    """The plans in force on this account, with what is left of each."""
    from demurly.domain.instalments import instalment_plans

    return list(instalment_plans(db, as_of=day, customer_code=customer_code)["plans"])


def _standing_hold(conn: Any, customer_id: int, as_of: str) -> dict[str, Any]:
    """Whether the account is stopped, and for how long, on the statement's day."""
    from demurly.store import credit_holds as holds_store

    standing = holds_store.open_hold(conn, customer_id)
    if standing is None:
        return {"held": False, "since": None, "reason": ""}
    if str(standing["placed_on"]) > as_of:
        return {"held": False, "since": None, "reason": ""}
    return {
        "held": True,
        "since": standing["placed_on"],
        "reason": standing["reason"],
    }


def _provision_for(buckets: dict[str, int]) -> int:
    """The allowance this customer's own ageing supports."""
    from demurly.domain.provision import bucket_shares

    shares = bucket_shares()
    return sum(round(amount * shares.get(label, 0.0) / 100) for label, amount in buckets.items())


def _age_label(days_late: int) -> str:
    """The ageing band one invoice falls in, on the same bands as the desk report."""
    if days_late <= 0:
        return "current"
    if days_late <= 30:
        return "0-30"
    if days_late <= 60:
        return "31-60"
    if days_late <= 90:
        return "61-90"
    return "90+"


def _standing_promises(conn: Any, *, customer_code: str, day: Any) -> list[dict[str, Any]]:
    """The promises a customer has made that have not been kept or broken yet."""
    from demurly.store import promise_chases as chases_store
    from demurly.store import promises as promises_store

    rows = promises_store.list_promises(conn, open_only=True, customer_code=customer_code)
    chased = chases_store.last_chase_by_promise(conn)
    out: list[dict[str, Any]] = []
    for row in rows:
        out.append(
            {
                "id": int(row["id"]),
                "invoice": row["invoice_number"],
                "promised_on": row["promised_on"],
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
                "days_left": days_between(day, parse_date(row["promised_on"], field="promised_on")),
                "last_chased_on": chased.get(int(row["id"])),
            }
        )
    out.sort(key=lambda item: item["promised_on"])
    return out


def _credit_held(conn: Any, customer_id: int) -> int:
    """Receipts of this customer that no invoice has claimed yet."""
    row = conn.execute(
        """
        SELECT COALESCE(sum(p.amount_cents), 0)
             - COALESCE((SELECT sum(a.amount_cents) FROM payment_allocations a
                         JOIN payments p2 ON p2.id = a.payment_id
                         WHERE p2.customer_id = :customer), 0) AS free
        FROM payments p
        WHERE p.customer_id = :customer
          AND NOT EXISTS (SELECT 1 FROM payment_reversals r WHERE r.payment_id = p.id)
        """,
        {"customer": customer_id},
    ).fetchone()
    return max(0, int(row["free"])) if row is not None else 0
