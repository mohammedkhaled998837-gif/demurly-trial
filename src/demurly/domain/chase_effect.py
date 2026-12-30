"""Whether chasing a promise actually brings the money in.

A chase log is easy to keep and easy to read wrongly: the desk that makes the most
calls looks like the busiest desk and not necessarily the one that collects. What
matters is what happened after the call. Each chase is scored by the promise it
was about: a promise that was kept after somebody chased it is a chase that
worked, one that broke afterwards is a chase that bought nothing but a day, and one
that is still open has no answer yet and is counted as waiting.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def chase_effect(
    db: Database,
    *,
    since: str | None = None,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """Chases by channel and by who made them, scored by what the promise did next.

    A promise chased after it was already settled is not scored at all: the call
    happened after the answer, and counting it either way would flatter or blame
    the wrong person.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT ch.id, ch.promise_id, ch.chased_on, ch.channel, ch.created_by,
               pr.promised_on, pr.amount_cents, pr.kept_on, pr.broken_on,
               cu.code AS customer_code
        FROM promise_chases ch
        JOIN payment_promises pr ON pr.id = ch.promise_id
        JOIN invoices v ON v.id = pr.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE (:since IS NULL OR ch.chased_on >= :since)
        ORDER BY ch.chased_on, ch.id
        """,
        {"since": since},
    )
    wanted = None if customer_code is None else customer_code.strip().upper()
    chases: list[dict[str, Any]] = []
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        chased = parse_date(str(row["chased_on"]), field="chased_on")
        kept_on = row["kept_on"]
        broken_on = row["broken_on"]
        outcome = "waiting"
        if (
            kept_on is not None
            and days_between(chased, parse_date(str(kept_on), field="kept_on")) >= 0
        ):
            outcome = "kept"
        elif (
            broken_on is not None
            and days_between(chased, parse_date(str(broken_on), field="broken_on")) >= 0
        ):
            outcome = "broken"
        chases.append(
            {
                "promise": int(row["promise_id"]),
                "customer": code,
                "channel": row["channel"],
                "chased_on": row["chased_on"],
                "chased_month": str(row["chased_on"])[:7],
                "by": row["created_by"],
                "promised_on": row["promised_on"],
                "amount": format_cents(int(row["amount_cents"])),
                "amount_cents": int(row["amount_cents"]),
                "outcome": outcome,
            }
        )
    scored = [chase for chase in chases if chase["outcome"] != "waiting"]
    by_channel = _roll(chases, "channel")
    by_customer = _roll(chases, "customer")
    by_actor = _roll(chases, "by")
    by_month = sorted(_roll(chases, "chased_month"), key=lambda row: str(row["chased_month"]))
    return {
        "since": since,
        "customer": wanted,
        "chases": chases,
        "count": len(chases),
        "kept": sum(1 for chase in chases if chase["outcome"] == "kept"),
        "broken": sum(1 for chase in chases if chase["outcome"] == "broken"),
        "waiting": sum(1 for chase in chases if chase["outcome"] == "waiting"),
        "kept_share": round(
            100.0 * sum(1 for chase in scored if chase["outcome"] == "kept") / len(scored), 1
        )
        if scored
        else 0.0,
        "collected_cents": sum(
            int(chase["amount_cents"]) for chase in chases if chase["outcome"] == "kept"
        ),
        "collected": format_cents(
            sum(int(chase["amount_cents"]) for chase in chases if chase["outcome"] == "kept")
        ),
        "by_channel": by_channel,
        "by_customer": by_customer,
        "by_actor": by_actor,
        "by_month": by_month,
    }


def _roll(chases: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """Chase outcomes grouped by one column, with the share that brought money in."""
    buckets: dict[str, dict[str, Any]] = {}
    for chase in chases:
        bucket = buckets.setdefault(
            str(chase[key]),
            {
                key: str(chase[key]),
                "chases": 0,
                "kept": 0,
                "broken": 0,
                "scored": 0,
                "collected_cents": 0,
            },
        )
        bucket["chases"] = int(bucket["chases"]) + 1
        if chase["outcome"] == "waiting":
            continue
        bucket["scored"] = int(bucket["scored"]) + 1
        if chase["outcome"] == "kept":
            bucket["kept"] = int(bucket["kept"]) + 1
            bucket["collected_cents"] = int(bucket["collected_cents"]) + int(chase["amount_cents"])
        else:
            bucket["broken"] = int(bucket["broken"]) + 1
    rows = [
        {
            key: bucket[key],
            "chases": bucket["chases"],
            "kept": bucket["kept"],
            "broken": bucket["broken"],
            "kept_share": round(100.0 * int(bucket["kept"]) / int(bucket["scored"]), 1)
            if int(bucket["scored"])
            else 0.0,
            "collected": format_cents(int(bucket["collected_cents"])),
        }
        for bucket in buckets.values()
    ]
    rows.sort(key=lambda row: (-int(row["kept"]), -float(row["kept_share"])))
    return rows


__all__ = ["chase_effect"]
