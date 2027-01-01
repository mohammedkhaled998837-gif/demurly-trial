"""The calls a controller makes today, in the order the money is at risk.

A desk has four reports that each answer one question: what is late, what was
promised, what is over the limit and what is stopped. None of them says who to
ring first. The call list puts the four together into one queue, ranks each
account by what is at risk rather than by what is owed, and says what the call is
about, so the first name on the list is the one that costs the most to postpone.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from demurly.domain.credit_reporting import exposure
from demurly.domain.credits import unused_money
from demurly.domain.dates import format_date, parse_date
from demurly.domain.held import held as held_money
from demurly.domain.money import format_cents
from demurly.domain.promises import promise_summary
from demurly.domain.receivables import ageing
from demurly.domain.shortfalls import shortfalls
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import credit_holds as holds_store
from demurly.store.db import Database


def call_list(
    db: Database,
    *,
    as_of: str,
    limit: int = 20,
    customer_code: str | None = None,
    min_amount_cents: int = 0,
) -> dict[str, Any]:
    """The accounts worth a call, worst first.

    The rank is money at risk, not money owed: a small balance past ninety days is
    a worse sign than a large one that is ten days late, and a stop with a broken
    promise behind it outranks both. ``min_amount_cents`` drops the small ones so a
    controller reads a page rather than the whole book.
    """
    if limit <= 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "limit must be at least one", field="limit")
    if min_amount_cents < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "min amount cannot be negative", field="min_amount"
        )
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    exposures = {
        str(row["customer"]): row for row in exposure(db, customer_code=wanted)["customers"]
    }
    ageings = {
        str(row["customer_code"]): row
        for row in ageing(db, as_of=day.isoformat(), customer_code=wanted)["customers"]
    }
    promises = promise_summary(db, as_of=day.isoformat(), customer_code=wanted)
    promised_rows = {str(row["customer"]): row for row in promises["by_customer"]}
    late_promises: dict[str, int] = {}
    unchased: dict[str, int] = {}
    for entry in promises["late"]:
        code = str(entry["customer"])
        late_promises[code] = late_promises.get(code, 0) + 1
        if entry.get("last_chased_on") is None:
            unchased[code] = unchased.get(code, 0) + 1
    frozen = {
        str(row["customer"]): row
        for row in held_money(db, as_of=day.isoformat(), customer_code=wanted)["customers"]
    }
    gaps: dict[str, int] = {}
    for row in shortfalls(db, as_of=day.isoformat(), customer_code=wanted)["invoices"]:
        code = str(row["customer"])
        gaps[code] = gaps.get(code, 0) + int(row["uncovered_cents"])
    with db.transaction() as conn:
        holds = holds_store.open_hold_details(conn)
    codes = sorted(
        set(exposures) | set(ageings) | set(promised_rows) | set(holds) | set(frozen) | set(gaps)
    )
    rows: list[dict[str, Any]] = []
    for code in codes:
        if wanted is not None and code != wanted:
            continue
        exposure_row: Mapping[str, Any] = exposures.get(code, {})
        ageing_row = ageings.get(code, {})
        promised_row = promised_rows.get(code, {})
        outstanding = int(exposure_row.get("outstanding_cents", 0))
        late_cents = sum(
            int(ageing_row.get(bucket + "_cents", 0)) for bucket in ("31-60", "61-90", "90+")
        )
        old_cents = sum(int(ageing_row.get(bucket + "_cents", 0)) for bucket in ("61-90", "90+"))
        if outstanding < min_amount_cents and late_cents < min_amount_cents:
            continue
        disputed_cents = int(frozen.get(code, {}).get("amount_cents", 0))
        uncovered_cents = int(gaps.get(code, 0))
        disputed_days = int(frozen.get(code, {}).get("oldest_days", 0))
        standing_promises = int(promised_row.get("standing", 0))
        broken_promises = int(promised_row.get("late", 0))
        stopped = code in holds
        over_limit = bool(exposure_row.get("over_limit", False))
        # Paper in the drawer and parts already agreed change what the call is
        # about: the money is not lost, it is dated, and ringing the account to
        # demand it is the call that teaches a customer the plan meant nothing.
        covered_by_cheque = int(exposure_row.get("cheques_cents", 0))
        covered_by_plan = int(exposure_row.get("planned_cents", 0))
        covered = min(late_cents, covered_by_cheque + covered_by_plan)
        score = (
            late_cents + old_cents + disputed_cents + uncovered_cents + 2 * broken_promises * 1000
        )
        if stopped:
            score += 5_000
        if over_limit:
            score += 2_500
        if covered and not stopped and not over_limit:
            score = max(0, score - covered)
        if (
            late_cents == 0
            and broken_promises == 0
            and disputed_cents == 0
            and uncovered_cents == 0
            and not stopped
            and not over_limit
        ):
            continue
        rows.append(
            {
                "customer": code,
                "outstanding": format_cents(outstanding),
                "outstanding_cents": outstanding,
                "late": format_cents(late_cents),
                "late_cents": late_cents,
                "old": format_cents(old_cents),
                "over_limit": over_limit,
                "held": stopped,
                "promised": format_cents(int(promised_row.get("amount_cents", 0))),
                "promises_standing": standing_promises,
                "promises_late": late_promises.get(code, 0),
                "promises_unchased": unchased.get(code, 0),
                "disputed": format_cents(disputed_cents),
                "disputed_cents": disputed_cents,
                "disputed_days": disputed_days,
                "uncovered": format_cents(uncovered_cents),
                "uncovered_cents": uncovered_cents,
                "covered_cents": covered,
                "covered": format_cents(covered),
                "covered_by": (
                    "cheque"
                    if covered_by_cheque >= covered > 0
                    else ("plan" if covered > 0 else "")
                ),
                "score": score,
                "reason": _reason(
                    covered=covered,
                    covered_by_cheque=covered_by_cheque,
                    stopped=stopped,
                    over_limit=over_limit,
                    late_promises=late_promises.get(code, 0),
                    unchased=unchased.get(code, 0),
                    disputed_cents=disputed_cents,
                    uncovered_cents=uncovered_cents,
                    old_cents=old_cents,
                    late_cents=late_cents,
                ),
            }
        )
    rows.sort(key=lambda row: (-int(row["score"]), str(row["customer"])))
    from demurly.domain.segments import roll_up, segment_map

    by_segment = roll_up(
        rows,
        segments=segment_map(db),
        cents_keys=("late_cents", "disputed_cents", "uncovered_cents"),
    )
    shown = rows[:limit]
    unused = unused_money(
        db.connection, as_of=day.isoformat(), owing={str(row["customer"]) for row in shown}
    )
    held = {row["customer"]: row["on_account"] for row in unused}
    for row in shown:
        row["on_account"] = held.get(row["customer"], format_cents(0))
    return {
        "as_of": format_date(day),
        "on_account": unused,
        "customer": wanted,
        "limit": limit,
        "min_amount": format_cents(min_amount_cents),
        "calls": shown,
        "by_segment": by_segment,
        "count": len(shown),
        "accounts_at_risk": len(rows),
        "late_cents": sum(int(row["late_cents"]) for row in rows),
        "late": format_cents(sum(int(row["late_cents"]) for row in rows)),
        "disputed": format_cents(sum(int(row["disputed_cents"]) for row in rows)),
        "covered": format_cents(sum(int(row["covered_cents"]) for row in rows)),
        "covered_accounts": sum(1 for row in rows if int(row["covered_cents"]) > 0),
    }


def _reason(
    *,
    covered: int,
    covered_by_cheque: int,
    stopped: bool,
    over_limit: bool,
    late_promises: int,
    unchased: int,
    disputed_cents: int,
    uncovered_cents: int,
    old_cents: int,
    late_cents: int,
) -> str:
    """Why this account is on the list, in the words a controller would use."""
    if stopped:
        return "stopped: decide whether to release"
    if unchased:
        return "promise passed: nobody has chased it"
    if late_promises:
        return "promise passed: ask for the date it went"
    if disputed_cents:
        return "dispute frozen: decide it"
    if uncovered_cents:
        return "part paid: the gap has no plan"
    if over_limit:
        return "over the limit: settle before the next booking"
    if covered:
        if covered_by_cheque >= covered:
            return "cheque in the drawer: confirm it can be presented"
        return "on a plan: check the next part arrived"
    if old_cents:
        return "money past sixty days: ask what is holding it"
    if late_cents:
        return "money past thirty days: confirm the payment run"
    return "no money at risk"


__all__ = ["call_list"]
