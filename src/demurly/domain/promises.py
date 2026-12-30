"""Promises to pay: taking one, keeping it, and saying when it was broken."""

from __future__ import annotations

from typing import Any

from demurly.domain.identifiers import require_text
from demurly.domain.invoice_guards import positive_cents, require_live_invoice
from demurly.domain.money import format_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, billing, receipts
from demurly.store import promises as promises_store
from demurly.store.db import Database


def promise_payment(
    db: Database,
    *,
    actor: str,
    invoice_number: str,
    promised_on: str,
    amount: str,
    note: str = "",
) -> dict[str, Any]:
    """Record what a customer said about when they will pay.

    A promise is not money, but it is the only thing a controller has to work
    with between the call and the receipt, so it is kept against the invoice, with
    who took it and when it was made. A promise larger than the invoice still owes
    is refused: that is a deposit, not a promise to settle.
    """
    from demurly.domain.dates import format_date, parse_date

    cents = positive_cents(amount, label="a promise")
    day = parse_date(promised_on, field="promised_on")
    with db.transaction() as conn:
        invoice = billing.get_invoice(conn, invoice_number)
        require_live_invoice(invoice)
        due = int(invoice["total_cents"]) - receipts.settled_cents(conn, int(invoice["id"]))
        if cents > due:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"a promise of {format_cents(cents)} is more than the "
                f"{format_cents(max(0, due))} {invoice['number']} still owes",
                field="amount",
            )
        taker = require_text(actor, field="actor")
        promise_id = promises_store.insert_promise(
            conn,
            invoice_id=int(invoice["id"]),
            promised_on=format_date(day),
            amount_cents=cents,
            note=require_text(note, field="note", limit=500) if note else "",
            created_by=taker,
        )
        audit.record(
            conn,
            actor=taker,
            action="promise.taken",
            entity="invoice",
            entity_id=int(invoice["id"]),
            detail={
                "promise": promise_id,
                "promised_on": format_date(day),
                "amount_cents": cents,
            },
        )
        return promises_store.get_promise(conn, promise_id)


def keep_promise(db: Database, *, actor: str, promise_id: int, kept_on: str) -> dict[str, Any]:
    """Mark a promise as kept, because the money arrived."""
    from demurly.domain.dates import format_date, parse_date

    with db.transaction() as conn:
        promise = _open_promise(conn, promise_id)
        keeper = require_text(actor, field="actor")
        promises_store.mark_kept(
            conn, promise_id=promise_id, kept_on=format_date(parse_date(kept_on, field="kept_on"))
        )
        audit.record(
            conn,
            actor=keeper,
            action="promise.kept",
            entity="invoice",
            entity_id=int(promise["invoice_id"]),
            detail={"promise": promise_id},
        )
        return promises_store.get_promise(conn, promise_id)


def break_promise(
    db: Database, *, actor: str, promise_id: int, broken_on: str, reason: str
) -> dict[str, Any]:
    """Mark a promise as broken, with the reason the customer gave."""
    from demurly.domain.dates import format_date, parse_date

    with db.transaction() as conn:
        promise = _open_promise(conn, promise_id)
        breaker = require_text(actor, field="actor")
        promises_store.mark_broken(
            conn,
            promise_id=promise_id,
            broken_on=format_date(parse_date(broken_on, field="broken_on")),
            reason=require_text(reason, field="reason", limit=500),
        )
        audit.record(
            conn,
            actor=breaker,
            action="promise.broken",
            entity="invoice",
            entity_id=int(promise["invoice_id"]),
            detail={"promise": promise_id, "reason": reason},
        )
        return promises_store.get_promise(conn, promise_id)


def extend_promise(
    db: Database, *, actor: str, promise_id: int, to: str, reason: str
) -> dict[str, Any]:
    """Move a promise to a later day, because the customer asked for one.

    The most common thing a controller does is agree to "until Friday", and done by
    hand it means editing the date and losing the fact that it ever moved. Only a
    promise that is still open moves, and only later: a promise that can quietly
    come forward is a promise nobody has to keep.
    """
    from demurly.domain.dates import format_date, parse_date

    justification = require_text(reason, field="reason", limit=500)
    mover = require_text(actor, field="actor")
    target = format_date(parse_date(to, field="to"))
    with db.transaction() as conn:
        promise = _open_promise(conn, promise_id)
        current = str(promise["promised_on"])
        if target <= current:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"the promise is already for {current}; an extension has to be later than that",
                field="to",
            )
        promises_store.move_promised_on(
            conn,
            promise_id=promise_id,
            promised_on=target,
            note=f"moved to {target}: {justification}",
        )
        audit.record(
            conn,
            actor=mover,
            action="promise.extended",
            entity="invoice",
            entity_id=int(promise["invoice_id"]),
            detail={"promise": promise_id, "from": current, "to": target, "reason": justification},
        )
        return promises_store.get_promise(conn, promise_id)


def promise_view(db: Database, promise_id: int) -> dict[str, Any]:
    """One promise as it stands."""
    return promises_store.get_promise(db.connection, promise_id)


def _open_promise(conn: Any, promise_id: int) -> dict[str, Any]:
    """The promise, refused when it has already been settled one way or the other."""
    promise = promises_store.get_promise(conn, promise_id)
    if promise["kept_on"] is not None or promise["broken_on"] is not None:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"promise #{promise_id} is already "
            f"{'kept' if promise['kept_on'] is not None else 'broken'}",
            field="promise",
        )
    return promise


def _by_segment(
    db: Database, *, standing: list[dict[str, Any]], late: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """What each segment has promised, and how much of it has passed its date.

    A trade that promises often and misses often is a trade to talk to about
    terms, which the per-customer list cannot say because the customers that keep
    their word look the same as the ones that do not.
    """
    from demurly.domain.segments import roll_up, segment_map

    segments = segment_map(db)
    rows = [
        {
            "customer": entry["customer"],
            "promised_cents": int(entry["amount_cents"]),
            "late_cents": 0,
            "unchased": 0,
        }
        for entry in standing
    ]
    late_ids = {int(entry["id"]) for entry in late}
    for row, entry in zip(rows, standing, strict=True):
        if int(entry["id"]) in late_ids:
            row["late_cents"] = int(entry["amount_cents"])
        if entry.get("last_chased_on") is None and int(entry["id"]) in late_ids:
            row["unchased"] = 1
    rolled = roll_up(
        rows,
        segments=segments,
        cents_keys=("promised_cents", "late_cents"),
        count_key="unchased",
    )
    for row in rolled:
        row["unchased_promises"] = int(row.pop("unchased"))
    rolled.sort(key=lambda row: -int(row["late_cents"]))
    return rolled


__all__ = ["break_promise", "keep_promise", "promise_payment", "promise_view"]


PROMISE_AGE_BANDS: tuple[tuple[str, int, int | None], ...] = (
    ("0-7", 0, 7),
    ("8-30", 8, 30),
    ("31-90", 31, 90),
    ("90+", 91, None),
)

NOT_DUE = "not_due"


def promise_age_band(days_late: int) -> str:
    """The band a passed promise falls in, counted from the day it was promised for."""
    for label, low, high in PROMISE_AGE_BANDS:
        if days_late >= low and (high is None or days_late <= high):
            return label
    return PROMISE_AGE_BANDS[0][0]


def promise_summary(
    db: Database,
    *,
    as_of: str,
    customer_code: str | None = None,
    due_within: int | None = None,
    min_age: int | None = None,
) -> dict[str, Any]:
    """How the promises are going: what stands, what is late, and how many held.

    A promise is only useful if someone checks it, so the summary answers the two
    questions a controller has: what money is promised, and how often the promise
    was kept. A broken promise is not deleted, so the rate is over every promise
    that has been settled one way or the other.
    """
    from demurly.domain.dates import days_between, format_date, parse_date

    if min_age is not None and min_age < 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "min_age cannot be negative", field="min_age")
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    from demurly.store import promise_chases as chases_store

    rows = promises_store.list_promises(db.connection, customer_code=wanted)
    last_chase = chases_store.last_chase_by_promise(db.connection)
    standing: list[dict[str, Any]] = []
    late: list[dict[str, Any]] = []
    kept = 0
    broken = 0
    standing_cents = 0
    settled: dict[str, dict[str, int]] = {}
    for row in rows:
        if row["kept_on"] is not None:
            kept += 1
            account = settled.setdefault(str(row["customer_code"]), {"kept": 0, "broken": 0})
            account["kept"] = int(account["kept"]) + 1
            continue
        if row["broken_on"] is not None:
            broken += 1
            account = settled.setdefault(str(row["customer_code"]), {"kept": 0, "broken": 0})
            account["broken"] = int(account["broken"]) + 1
            continue
        entry = {
            "id": int(row["id"]),
            "invoice": row["invoice_number"],
            "customer": row["customer_code"],
            "promised_on": row["promised_on"],
            "amount": format_cents(int(row["amount_cents"])),
            "amount_cents": int(row["amount_cents"]),
            "days_left": days_between(day, parse_date(row["promised_on"], field="promised_on")),
        }
        entry["age_band"] = (
            NOT_DUE if int(entry["days_left"]) >= 0 else promise_age_band(-int(entry["days_left"]))
        )
        chased = last_chase.get(int(entry["id"]))
        entry["last_chased_on"] = chased
        entry["days_since_chase"] = (
            None if chased is None else days_between(parse_date(chased, field="chased_on"), day)
        )
        standing.append(entry)
        standing_cents += int(row["amount_cents"])
        if entry["days_left"] < 0:
            late.append(entry)
    standing.sort(key=lambda item: item["promised_on"])
    bands: list[dict[str, Any]] = []
    for label, _low, _high in PROMISE_AGE_BANDS:
        in_band = [entry for entry in late if entry["age_band"] == label]
        total_cents = sum(int(entry["amount_cents"]) for entry in in_band)
        bands.append(
            {
                "band": label,
                "promises": len(in_band),
                "amount_cents": total_cents,
                "amount": format_cents(total_cents),
            }
        )
    not_due = [entry for entry in standing if entry["age_band"] == NOT_DUE]
    bands.append(
        {
            "band": NOT_DUE,
            "promises": len(not_due),
            "amount_cents": sum(int(entry["amount_cents"]) for entry in not_due),
            "amount": format_cents(sum(int(entry["amount_cents"]) for entry in not_due)),
        }
    )
    if min_age is not None:
        late = [entry for entry in late if -int(entry["days_left"]) >= min_age]
    due_soon = [
        entry
        for entry in standing
        if due_within is not None and 0 <= int(entry["days_left"]) <= due_within
    ]
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in standing:
        bucket = by_customer.setdefault(
            str(entry["customer"]),
            {
                "customer": entry["customer"],
                "standing": 0,
                "late": 0,
                "amount_cents": 0,
                "amount": format_cents(0),
            },
        )
        bucket["standing"] = int(bucket["standing"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(entry["amount_cents"])
        bucket["amount"] = format_cents(int(bucket["amount_cents"]))
        if int(entry["days_left"]) < 0:
            bucket["late"] = int(bucket["late"]) + 1
    for code, counts in settled.items():
        bucket = by_customer.setdefault(
            code,
            {
                "customer": code,
                "standing": 0,
                "late": 0,
                "amount_cents": 0,
                "amount": format_cents(0),
            },
        )
        bucket["kept"] = int(counts["kept"])
        bucket["broken"] = int(counts["broken"])
        total = int(counts["kept"]) + int(counts["broken"])
        bucket["kept_share"] = round(100.0 * int(counts["kept"]) / total, 1) if total else 0.0
    customers = sorted(by_customer.values(), key=lambda row: -int(row["amount_cents"]))
    settled_count = kept + broken
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "standing": standing,
        "late": late,
        "kept": kept,
        "broken": broken,
        "kept_pct": None if settled_count == 0 else round(kept * 100 / settled_count, 1),
        "promised_cents": standing_cents,
        "promised": format_cents(standing_cents),
        "by_customer": customers,
        "by_segment": _by_segment(db, standing=standing, late=late),
        "due_within": due_within,
        "due_soon": due_soon,
        "min_age": min_age,
        "unchased_late": [entry for entry in late if entry["last_chased_on"] is None],
        "unchased_late_count": sum(1 for entry in late if entry["last_chased_on"] is None),
        "ageing": bands,
        "late_cents": sum(int(entry["amount_cents"]) for entry in late),
        "late_total": format_cents(sum(int(entry["amount_cents"]) for entry in late)),
    }


def keep_from_payment(db: Database, *, customer_id: int, paid_on: str) -> dict[str, Any]:
    """Keep the promises a receipt has now answered, on the day the money arrived.

    A promise that stays standing after the invoice it was made for is paid reads
    on the desk's list as a customer who has not called, and the next chase goes to
    somebody who has already paid. Only promises whose invoice is fully settled are
    kept: money that paid part of a bill answered part of the promise, not all of it.
    """
    from demurly.domain.balances import invoice_due_cents
    from demurly.domain.dates import format_date, parse_date

    day = format_date(parse_date(paid_on, field="paid_on"))
    kept: list[int] = []
    with db.transaction() as conn:
        for promise in promises_store.list_promises(conn, open_only=True):
            invoice_id = int(promise["invoice_id"])
            owner = conn.execute(
                "SELECT customer_id FROM invoices WHERE id = :id", {"id": invoice_id}
            ).fetchone()
            if owner is None or int(owner["customer_id"]) != customer_id:
                continue
            if invoice_due_cents(conn, invoice_id) > 0:
                continue
            promises_store.mark_kept(conn, promise_id=int(promise["id"]), kept_on=day)
            kept.append(int(promise["id"]))
    return {"kept": kept, "kept_count": len(kept)}
