"""Credit policy per segment: the terms a trade starts on.

A desk that bills forwarders at thirty days and carriers at forty-five types the
same numbers on every new customer, and the one it mistypes is the one that ends
up with no claim window. The policy is that decision written down once per
segment, applied when a customer is registered, and overridable per customer when
somebody negotiates something different.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.identifiers import require_text
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit
from demurly.store import segment_policies as policies_store
from demurly.store.db import Database

DEFAULT_TERMS_DAYS = 30


def set_segment_policy(
    db: Database,
    *,
    actor: str,
    segment: str,
    payment_terms_days: int | None = None,
    credit_limit_cents: int | None = None,
    claim_window_days: int | None = None,
) -> dict[str, Any]:
    """Write the terms a segment trades on, keeping the ones not given.

    A policy with no terms in it is refused: the point of writing it down is that
    a new customer starts somewhere, and a policy that starts nowhere is worse
    than no policy at all.
    """
    taker = require_text(actor, field="actor")
    label = require_text(segment, field="segment", limit=40).upper()
    with db.transaction() as conn:
        standing = policies_store.get_policy(conn, label) or {}
        terms = _pick(payment_terms_days, standing.get("payment_terms_days"), DEFAULT_TERMS_DAYS)
        limit = _pick(credit_limit_cents, standing.get("credit_limit_cents"), 0)
        claim = _pick(claim_window_days, standing.get("claim_window_days"), 0)
        _check(terms, limit, claim)
        policies_store.upsert_policy(
            conn,
            segment=label,
            payment_terms_days=terms,
            credit_limit_cents=limit,
            claim_window_days=claim,
            updated_by=taker,
        )
        audit.record(
            conn,
            actor=taker,
            action="segment.policy",
            entity="segment",
            entity_id=0,
            detail={
                "segment": label,
                "terms": terms,
                "limit_cents": limit,
                "claim": claim,
            },
        )
        stored = policies_store.get_policy(conn, label) or {}
    return _view(stored)


def remove_segment_policy(db: Database, *, actor: str, segment: str) -> dict[str, Any]:
    """Drop a segment's policy, so its customers go back to the desk default."""
    taker = require_text(actor, field="actor")
    label = require_text(segment, field="segment", limit=40).upper()
    with db.transaction() as conn:
        standing = policies_store.get_policy(conn, label)
        if standing is None:
            raise DemurlyError(
                ErrorCode.NOT_FOUND, f"{label} has no policy to remove", field="segment"
            )
        policies_store.delete_policy(conn, label)
        audit.record(
            conn,
            actor=taker,
            action="segment.policy_removed",
            entity="segment",
            entity_id=0,
            detail={"segment": label},
        )
    return {"segment": label, "removed": True}


def segment_policies(db: Database) -> dict[str, Any]:
    """Every policy, with what a customer with no policy starts on."""
    with db.transaction() as conn:
        rows = policies_store.list_policies(conn)
    return {
        "policies": [_view(row) for row in rows],
        "count": len(rows),
        "default_terms_days": DEFAULT_TERMS_DAYS,
    }


def policy_for(conn: Any, segment: str) -> dict[str, Any] | None:
    """The policy a customer in this segment starts on, when one is written down."""
    if not segment:
        return None
    stored = policies_store.get_policy(conn, segment.upper())
    return None if stored is None else _view(stored)


def _pick(given: Any, standing: Any, fallback: int) -> int:
    """The value given, or the one already written, or the desk default."""
    if given is not None:
        return int(given)
    if standing is not None:
        return int(standing)
    return int(fallback)


def _check(terms: int, limit: int, claim: int) -> None:
    """Refuse terms the schema would refuse, naming the field."""
    if not 0 <= terms <= 365:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"payment terms must be between 0 and 365 days; got {terms}",
            field="payment_terms_days",
        )
    if limit < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "the credit limit cannot be negative", field="credit_limit"
        )
    if not 0 <= claim <= 365:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"the claim window must be between 0 and 365 days; got {claim}",
            field="claim_window_days",
        )


def _view(row: dict[str, Any]) -> dict[str, Any]:
    """One policy as the reports and the terminal want it."""
    from demurly.domain.money import format_cents

    return {
        "segment": str(row["segment"]),
        "payment_terms_days": int(row["payment_terms_days"]),
        "credit_limit_cents": int(row["credit_limit_cents"]),
        "credit_limit": format_cents(int(row["credit_limit_cents"])),
        "claim_window_days": int(row["claim_window_days"]),
        "updated_by": str(row["updated_by"]),
        "updated_at": str(row["updated_at"]),
    }


__all__ = [
    "DEFAULT_TERMS_DAYS",
    "policy_for",
    "remove_segment_policy",
    "segment_policies",
    "set_segment_policy",
]
