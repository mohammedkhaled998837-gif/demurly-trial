"""Chasing a promise: who asked, when, and what the customer said.

A promise is only worth the follow-up behind it. The summary already says which
promises have passed their date; this records the calls made about them, so a
controller picking up a file can see that the customer was asked twice last week
and told a third date, rather than ringing the same number cold.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.identifiers import require_text
from demurly.domain.money import format_cents
from demurly.specs.enums import ChaseChannel
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit
from demurly.store import promise_chases as chases_store
from demurly.store import promises as promises_store
from demurly.store.db import Database


def chase_promise(
    db: Database,
    *,
    actor: str,
    promise_id: int,
    chased_on: str,
    channel: ChaseChannel,
    note: str = "",
    next_on: str | None = None,
) -> dict[str, Any]:
    """Record a chase against a standing promise.

    A chase on a promise that is already kept or broken is refused: the money has
    arrived or the promise has been given up on, and a chase recorded against it
    would read in the file as work nobody needed to do.
    """
    taker = require_text(actor, field="actor")
    day = format_date(parse_date(chased_on, field="chased_on"))
    following = None if next_on is None else format_date(parse_date(next_on, field="next_on"))
    if following is not None and following < day:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"the next chase on {following} cannot be before the chase on {day}",
            field="next_on",
        )
    with db.transaction() as conn:
        promise = promises_store.get_promise(conn, promise_id)
        if promise["kept_on"] is not None or promise["broken_on"] is not None:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"promise #{promise_id} is already settled; a chase would be work nobody needed",
                field="promise",
            )
        chase_id = chases_store.insert_chase(
            conn,
            promise_id=promise_id,
            chased_on=day,
            channel=channel.value,
            note=require_text(note, field="note", limit=500) if note else "",
            next_on=following,
            created_by=taker,
        )
        audit.record(
            conn,
            actor=taker,
            action="promise.chased",
            entity="invoice",
            entity_id=int(promise["invoice_id"]),
            detail={"promise": promise_id, "chase": chase_id, "channel": channel.value},
        )
    return {
        "chase_id": chase_id,
        "promise_id": promise_id,
        "invoice": promise["invoice_number"],
        "customer": promise["customer_code"],
        "chased_on": day,
        "channel": channel.value,
        "note": note,
        "next_on": following,
    }


def promise_chases(
    db: Database,
    *,
    as_of: str,
    promise_id: int | None = None,
    customer_code: str | None = None,
    since: str | None = None,
) -> dict[str, Any]:
    """The chase log, newest first, with what it says about the promises behind it.

    A promise nobody has chased since it passed its date is the one that turns
    into a bad debt, so each row carries how long it has been since the last
    chase and whether a next one was agreed.
    """
    day = parse_date(as_of, field="as_of")
    wanted = (
        None if customer_code is None else require_text(customer_code, field="customer").upper()
    )
    opened = None if since is None else format_date(parse_date(since, field="since"))
    with db.transaction() as conn:
        rows = chases_store.list_chases(
            conn, promise_id=promise_id, customer_code=wanted, since=opened
        )
    entries = [
        {
            "chase_id": int(row["id"]),
            "promise_id": int(row["promise_id"]),
            "invoice": row["invoice_number"],
            "customer": row["customer_code"],
            "promised_on": row["promised_on"],
            "promised": format_cents(int(row["amount_cents"])),
            "chased_on": row["chased_on"],
            "days_since": days_between(parse_date(row["chased_on"], field="chased_on"), day),
            "channel": row["channel"],
            "note": row["note"],
            "next_on": row["next_on"],
            "chased_by": row["created_by"],
        }
        for row in rows
    ]
    due_again = [
        entry
        for entry in entries
        if entry["next_on"] is not None and str(entry["next_on"]) <= day.isoformat()
    ]
    return {
        "as_of": format_date(day),
        "promise": promise_id,
        "customer": wanted,
        "since": opened,
        "chases": entries,
        "count": len(entries),
        "due_again": due_again,
        "due_again_count": len(due_again),
        "customers": sorted({str(entry["customer"]) for entry in entries}),
    }


def chase_list(
    db: Database,
    *,
    as_of: str,
    customer_code: str | None = None,
    include_future: bool = False,
) -> dict[str, Any]:
    """The follow-ups that have come due, one line per promise, soonest first.

    A chase with a next date is a promise the desk made to itself, and a list of
    those dates is the only thing that makes the log useful on a Monday morning.
    ``include_future`` adds the ones agreed for later, which is how a controller
    plans the week rather than the day.
    """
    day = parse_date(as_of, field="as_of")
    log = promise_chases(db, as_of=as_of, customer_code=customer_code)
    latest: dict[int, dict[str, Any]] = {}
    for entry in log["chases"]:
        latest.setdefault(int(entry["promise_id"]), entry)
    rows: list[dict[str, Any]] = []
    for promise_id, entry in latest.items():
        next_on = entry["next_on"]
        if next_on is None:
            continue
        # Positive means the agreed day is still ahead, negative means it has passed.
        due = days_between(day, parse_date(str(next_on), field="next_on"))
        if due > 0 and not include_future:
            continue
        rows.append(
            {
                "promise_id": promise_id,
                "customer": entry["customer"],
                "invoice": entry["invoice"],
                "promised_on": entry["promised_on"],
                "promised": entry["promised"],
                "last_chased_on": entry["chased_on"],
                "next_on": next_on,
                "days_until": due,
                "overdue": due < 0,
                "channel": entry["channel"],
            }
        )
    rows.sort(key=lambda row: (int(row["days_until"]), str(row["customer"])))
    return {
        "as_of": format_date(day),
        "customer": log["customer"],
        "include_future": include_future,
        "follow_ups": rows,
        "count": len(rows),
        "overdue": [row for row in rows if row["overdue"]],
        "overdue_count": sum(1 for row in rows if row["overdue"]),
    }


__all__ = ["chase_list", "chase_promise", "promise_chases"]
