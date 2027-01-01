"""CSV out for the credit desk: the review, the stop register, the calls and gaps.

These files are read by people working a phone rather than by an accountant
reconciling a ledger, so they live apart from the accounting exports: the columns
carry verdicts and reasons, and the order of the rows is part of the answer.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from demurly.domain.csv_rows import writer as csv_writer
from demurly.store.db import Database

CREDIT_REVIEW_COLUMNS = (
    "customer",
    "outstanding",
    "expected",
    "promised",
    "late",
    "provision",
    "dso_days",
    "verdict",
)

CREDIT_VERDICTS = ("hold", "watch", "ok")

SEGMENT_VERDICT_COLUMNS = ("segment", "accounts", "holds", "watches", "ok")

DRIFT_COLUMNS = (
    "customer",
    "segment",
    "terms",
    "policy_terms",
    "terms_drift",
    "credit_limit",
    "policy_limit",
    "claim",
    "policy_claim",
)

SEGMENT_COLUMNS = (
    "segment",
    "accounts",
    "outstanding",
    "late_60",
    "dso_days",
    "promised",
    "promises_late",
    "policy_terms",
    "disputed",
    "stopped",
)

SEGMENT_GAP_COLUMNS = ("segment", "gap", "promised", "uncovered")

SHORTFALL_COLUMNS = (
    "number",
    "customer",
    "due_on",
    "total",
    "paid",
    "gap",
    "paid_pct",
    "days_late",
    "last_payment_on",
    "days_since_payment",
    "promised",
    "uncovered",
)

CREDIT_HOLD_COLUMNS = (
    "customer",
    "customer_name",
    "reason",
    "exposure",
    "placed_on",
    "placed_by",
    "days_held",
    "age_band",
    "released_on",
    "released_by",
    "release_reason",
)

CALL_LIST_COLUMNS = (
    "customer",
    "outstanding",
    "on_account",
    "late",
    "old",
    "promised",
    "promises_late",
    "uncovered",
    "over_limit",
    "held",
    "reason",
)


def export_credit_review(
    db: Database,
    *,
    path: Path,
    as_of: str,
    customer_code: str | None = None,
    only: str | None = None,
    by_segment: bool = False,
) -> dict[str, Any]:
    """Write the credit review as a CSV, one line per account with its verdict.

    The desk works the phone from this file: the accounts on hold first, then the
    ones on watch, and `--only` writes just the one list when a controller wants
    that list alone rather than the whole book.
    """
    from demurly.domain.credit_reporting import credit_review

    wanted = None if only is None else only.strip().lower()
    if wanted is not None and wanted not in CREDIT_VERDICTS:
        raise ValueError(f"unknown verdict {only!r}; pick one of {', '.join(CREDIT_VERDICTS)}")
    payload = credit_review(db, as_of=as_of, customer_code=customer_code)
    rows = [row for row in payload["customers"] if wanted is None or row["verdict"] == wanted]
    if by_segment:
        with csv_writer(path, SEGMENT_VERDICT_COLUMNS) as writer:
            for row in payload["by_segment"]:
                writer.writerow({column: row[column] for column in SEGMENT_VERDICT_COLUMNS})
    else:
        with csv_writer(path, CREDIT_REVIEW_COLUMNS) as writer:
            for row in rows:
                writer.writerow({column: row[column] for column in CREDIT_REVIEW_COLUMNS})
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "customer": payload["customer"],
        "rows": len(payload["by_segment"]) if by_segment else len(rows),
        "by_segment": by_segment,
        "only": wanted,
        "holds": payload["holds"],
        "watches": payload["watches"],
    }


def export_credit_holds(
    db: Database,
    *,
    path: Path,
    open_only: bool = True,
    customer_code: str | None = None,
    stale_days: int | None = None,
) -> dict[str, Any]:
    """Write the hold register as a CSV, so a credit meeting has the stops on paper.

    The register is short and every line is a decision someone made, so the export
    carries the reason, who placed it and how long it has stood rather than only the
    account code: a list of stopped accounts without reasons is a list nobody can
    act on.
    """
    from demurly.domain.credit_holds import credit_holds

    payload = credit_holds(
        db, open_only=open_only, customer_code=customer_code, stale_days=stale_days
    )
    with csv_writer(path, CREDIT_HOLD_COLUMNS) as writer:
        for row in payload["holds"]:
            writer.writerow({column: row[column] for column in CREDIT_HOLD_COLUMNS})
    return {
        "path": str(path),
        "customer": payload["customer"],
        "rows": payload["count"],
        "open_only": open_only,
        "stale_days": stale_days,
        "customers": payload["customers"],
        "summary": payload["summary"],
    }


def export_call_list(
    db: Database,
    *,
    path: Path,
    as_of: str,
    limit: int = 20,
    customer_code: str | None = None,
    min_amount_cents: int = 0,
) -> dict[str, Any]:
    """Write the day's calls as a CSV, in the order they should be made.

    A controller works the phone from a printed list, and the order on the paper is
    the whole value of it: the file keeps the ranking rather than sorting the
    accounts alphabetically, which would put the worst one wherever it fell.
    """
    from demurly.domain.call_list import call_list

    payload = call_list(
        db,
        as_of=as_of,
        limit=limit,
        customer_code=customer_code,
        min_amount_cents=min_amount_cents,
    )
    with csv_writer(path, CALL_LIST_COLUMNS) as writer:
        for row in payload["calls"]:
            writer.writerow({column: row[column] for column in CALL_LIST_COLUMNS})
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "customer": payload["customer"],
        "rows": payload["count"],
        "late": payload["late"],
        "accounts_at_risk": payload["accounts_at_risk"],
    }


def export_terms_drift(db: Database, *, path: Path, segment: str | None = None) -> dict[str, Any]:
    """Write the drifted accounts as a CSV, so somebody can work them one by one."""
    from demurly.domain.terms_drift import terms_drift

    payload = terms_drift(db, segment=segment)
    with csv_writer(path, DRIFT_COLUMNS) as writer:
        for row in payload["customers"]:
            writer.writerow({column: row[column] for column in DRIFT_COLUMNS})
    return {
        "path": str(path),
        "segment": payload["segment"],
        "rows": payload["count"],
        "segments": payload["segments"],
    }


def export_segments(
    db: Database,
    *,
    path: Path,
    as_of: str,
    days: int = 90,
    min_accounts: int = 0,
) -> dict[str, Any]:
    """Write the segment page as a CSV for the meeting that argues about trades.

    The file keeps the order of the report, which is the slowest-paying segment
    first: a manager reading the top of the page is reading the trade that needs
    the conversation.
    """
    from demurly.domain.segment_report import segment_report

    payload = segment_report(db, as_of=as_of, days=days, min_accounts=min_accounts)
    with csv_writer(path, SEGMENT_COLUMNS) as writer:
        for row in payload["segments"]:
            writer.writerow({column: row[column] for column in SEGMENT_COLUMNS})
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "rows": payload["count"],
        "outstanding": payload["outstanding"],
        "days": days,
    }


def export_shortfalls(
    db: Database,
    *,
    path: Path,
    as_of: str,
    customer_code: str | None = None,
    min_amount_cents: int = 0,
    min_days: int = 0,
    by_segment: bool = False,
) -> dict[str, Any]:
    """Write the part-paid invoices as a CSV, biggest gap first.

    The file is what a cashier reconciles against the bank statement, so it keeps
    the day the money last came in beside the gap: a shortfall with no recent
    payment behind it is a different call than one a customer is working through.
    """
    from demurly.domain.shortfalls import shortfalls

    payload = shortfalls(
        db,
        as_of=as_of,
        customer_code=customer_code,
        min_amount_cents=min_amount_cents,
        min_days=min_days,
    )
    if by_segment:
        with csv_writer(path, SEGMENT_GAP_COLUMNS) as writer:
            for row in payload["by_segment"]:
                writer.writerow({column: row[column] for column in SEGMENT_GAP_COLUMNS})
    else:
        with csv_writer(path, SHORTFALL_COLUMNS) as writer:
            for row in payload["invoices"]:
                writer.writerow({column: row[column] for column in SHORTFALL_COLUMNS})
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "customer": payload["customer"],
        "rows": len(payload["by_segment"]) if by_segment else payload["count"],
        "by_segment": by_segment,
        "gap": payload["gap"],
        "uncovered": payload["uncovered"],
    }
