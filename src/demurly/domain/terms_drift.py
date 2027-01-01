"""Where a customer's terms have drifted from the trade's policy.

A policy is only worth writing down if somebody notices when an account stops
following it. Terms get negotiated one call at a time, and a customer on sixty
days inside a trade that trades at thirty is either a deal somebody made or a
typo nobody caught; this report is how the desk tells the two apart.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.domain.segment_policies import segment_policies
from demurly.store import organisation
from demurly.store.db import Database


def terms_drift(
    db: Database, *, segment: str | None = None, customer_code: str | None = None
) -> dict[str, Any]:
    """Every customer whose terms, limit or claim window differ from its policy.

    A customer in a segment with no policy is left out rather than reported as
    drifting: there is nothing written down for it to drift from, and a list of
    every ungrouped account would bury the ones that matter.
    """
    wanted = None if segment is None else segment.strip().upper()
    policies = {str(row["segment"]): row for row in segment_policies(db)["policies"]}
    rows: list[dict[str, Any]] = []
    for customer in organisation.list_customers(db.connection, active_only=False):
        if customer_code and customer["code"] != customer_code.strip().upper():
            continue
        label = str(customer["segment"] or "")
        if not label or (wanted is not None and label != wanted):
            continue
        policy = policies.get(label)
        if policy is None:
            continue
        differences = {
            "terms": int(customer["payment_terms_days"]) - int(policy["payment_terms_days"]),
            "limit": int(customer["credit_limit_cents"]) - int(policy["credit_limit_cents"]),
            "claim": int(customer["claim_window_days"]) - int(policy["claim_window_days"]),
        }
        if not any(differences.values()):
            continue
        rows.append(
            {
                "customer": customer["code"],
                "segment": label,
                "terms": int(customer["payment_terms_days"]),
                "policy_terms": int(policy["payment_terms_days"]),
                "terms_drift": differences["terms"],
                "credit_limit": format_cents(int(customer["credit_limit_cents"])),
                "policy_limit": format_cents(int(policy["credit_limit_cents"])),
                "limit_drift_cents": differences["limit"],
                "claim": int(customer["claim_window_days"]),
                "policy_claim": int(policy["claim_window_days"]),
                "claim_drift": differences["claim"],
            }
        )
    rows.sort(key=lambda row: (-abs(int(row["terms_drift"])), str(row["customer"])))
    return {
        "segment": wanted,
        "customers": rows,
        "count": len(rows),
        "segments": sorted({str(row["segment"]) for row in rows}),
    }


__all__ = ["terms_drift"]
