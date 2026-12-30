"""Stopping an account by hand, and lifting the stop when the reason is gone.

The credit review decides a verdict from the ledger: over the limit is a hold,
late money is a watch. Some stops are not in the ledger at all, because a
controller agreed a stop on the phone while a dispute was pending, and a review
that ignored that would tell the desk to keep trading. So a stop can also be
placed and lifted by hand, and the review reads it as one more reason to hold.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import format_date, parse_date
from demurly.domain.identifiers import require_text
from demurly.domain.money import format_cents
from demurly.domain.reporting import today
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, invoice_balances
from demurly.store import credit_holds as holds_store
from demurly.store import customers as customers_store
from demurly.store.db import Database


def place_credit_hold(
    db: Database,
    *,
    actor: str,
    customer_code: str,
    reason: str,
    placed_on: str | None = None,
) -> dict[str, Any]:
    """Stop a customer's account until someone lifts it.

    One hold at a time: a second one on the same account is refused rather than
    stacked, because two open holds give two people two different reasons to
    release and neither of them can close the account alone.
    """
    taker = require_text(actor, field="actor")
    why = require_text(reason, field="reason", limit=500)
    day = format_date(parse_date(placed_on, field="placed_on") if placed_on else today())
    with db.transaction() as conn:
        customer = customers_store.get_customer(conn, customer_code)
        standing = holds_store.open_hold(conn, int(customer["id"]))
        if standing is not None:
            raise DemurlyError(
                ErrorCode.TRANSITION_BLOCKED,
                f"{customer['code']} is already on hold since {standing['placed_on']}: "
                f"{standing['reason']}",
                field="customer",
            )
        owed = invoice_balances.outstanding_cents(conn, int(customer["id"]))
        hold_id = holds_store.insert_hold(
            conn,
            customer_id=int(customer["id"]),
            reason=why,
            placed_on=day,
            placed_by=taker,
            exposure_cents=owed,
        )
        audit.record(
            conn,
            actor=taker,
            action="credit.hold",
            entity="customer",
            entity_id=int(customer["id"]),
            detail={
                "hold_id": hold_id,
                "reason": why,
                "placed_on": day,
                "exposure_cents": owed,
            },
        )
    return {
        "hold_id": hold_id,
        "customer": customer["code"],
        "reason": why,
        "placed_on": day,
        "placed_by": taker,
        "exposure": format_cents(owed),
        "open": True,
    }


def release_credit_hold(
    db: Database,
    *,
    actor: str,
    customer_code: str,
    reason: str = "",
    released_on: str | None = None,
) -> dict[str, Any]:
    """Lift the standing hold, saying why it no longer applies.

    Releasing an account that is not on hold is refused: a release that quietly
    does nothing reads in the audit log as though someone had cleared the account.
    """
    taker = require_text(actor, field="actor")
    why = reason.strip()[:500]
    day = format_date(parse_date(released_on, field="released_on") if released_on else today())
    with db.transaction() as conn:
        customer = customers_store.get_customer(conn, customer_code)
        standing = holds_store.open_hold(conn, int(customer["id"]))
        if standing is None:
            raise DemurlyError(
                ErrorCode.NOT_FOUND,
                f"{customer['code']} has no hold to release",
                field="customer",
            )
        hold_id = int(standing["id"])
        holds_store.release_hold(
            conn,
            hold_id=hold_id,
            released_on=day,
            released_by=taker,
            release_reason=why,
        )
        audit.record(
            conn,
            actor=taker,
            action="credit.release",
            entity="customer",
            entity_id=int(customer["id"]),
            detail={"hold_id": hold_id, "reason": why, "released_on": day},
        )
        hold = holds_store.get_hold(conn, hold_id)
    return {
        "hold_id": hold_id,
        "customer": customer["code"],
        "placed_on": hold["placed_on"],
        "released_on": day,
        "released_by": taker,
        "reason": hold["reason"],
        "release_reason": why,
        "open": False,
    }


HOLD_AGE_BANDS: tuple[tuple[str, int, int | None], ...] = (
    ("0-7", 0, 7),
    ("8-30", 8, 30),
    ("31-90", 31, 90),
    ("90+", 91, None),
)


def hold_age_band(days: int) -> str:
    """The band a standing stop falls in, on the bands the review argues about."""
    for label, low, high in HOLD_AGE_BANDS:
        if days >= low and (high is None or days <= high):
            return label
    return HOLD_AGE_BANDS[0][0]


def credit_holds(
    db: Database,
    *,
    open_only: bool = True,
    customer_code: str | None = None,
    stale_days: int | None = None,
) -> dict[str, Any]:
    """The hold register, with how long each stop has been standing.

    A stop that has stood for weeks is the one a controller forgets: the reason it
    was placed has usually been settled, and nobody lifted it. ``stale_days`` keeps
    only the stops that old, so the weekly review reads the ones that need a
    decision instead of the whole register.
    """
    wanted = (
        None if customer_code is None else require_text(customer_code, field="customer").upper()
    )
    if stale_days is not None and stale_days < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            "stale days cannot be negative",
            field="stale_days",
        )
    with db.transaction() as conn:
        rows = holds_store.list_holds(conn, open_only=open_only, customer_code=wanted)
    today_day = today()
    entries: list[dict[str, Any]] = []
    for row in rows:
        placed = parse_date(str(row["placed_on"]), field="placed_on")
        ended = row["released_on"]
        until = parse_date(str(ended), field="released_on") if ended else today_day
        entries.append(
            {
                "hold_id": int(row["id"]),
                "customer": row["customer_code"],
                "customer_name": row["customer_name"],
                "reason": row["reason"],
                "exposure": format_cents(int(row["exposure_cents"])),
                "placed_on": row["placed_on"],
                "placed_by": row["placed_by"],
                "days_held": max(0, (until - placed).days),
                "age_band": hold_age_band(max(0, (until - placed).days)),
                "released_on": ended,
                "released_by": row["released_by"],
                "release_reason": row["release_reason"],
                "open": ended is None,
            }
        )
    standing = [entry for entry in entries if entry["open"]]
    ageing = [
        {
            "band": label,
            "holds": sum(1 for entry in standing if entry["age_band"] == label),
        }
        for label, _low, _high in HOLD_AGE_BANDS
    ]
    oldest = max((int(entry["days_held"]) for entry in standing), default=0)
    stale = [
        entry for entry in standing if stale_days is not None and entry["days_held"] >= stale_days
    ]
    shown = entries if stale_days is None else stale
    return {
        "customer": wanted,
        "open_only": open_only,
        "stale_days": stale_days,
        "holds": shown,
        "count": len(shown),
        "customers": [entry["customer"] for entry in shown if entry["open"]],
        "ageing": ageing,
        "summary": {
            "open": len(standing),
            "closed": len(entries) - len(standing),
            "oldest_days": oldest,
            "stale": len(stale),
        },
    }


__all__ = [
    "HOLD_AGE_BANDS",
    "credit_holds",
    "hold_age_band",
    "place_credit_hold",
    "release_credit_hold",
]
