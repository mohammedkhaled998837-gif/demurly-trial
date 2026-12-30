"""Registration services: places, carriers, customers, equipment and bookings.

Each service opens one transaction, writes the row and its audit entry together,
and returns the stored record. Nothing here decides money; that is the clock's
job.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.containers import normalise_container_number
from demurly.specs.enums import (
    ContainerStatus,
    LocationKind,
)
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, equipment, organisation
from demurly.store.db import Database


def register_location(
    db: Database,
    *,
    actor: str,
    code: str,
    name: str,
    kind: LocationKind,
    country_code: str | None = None,
) -> dict[str, Any]:
    """Create a port, depot or warehouse."""
    with db.transaction() as conn:
        location_id = organisation.create_location(
            conn, code=code, name=name, kind=kind, country_code=country_code
        )
        audit.record(
            conn,
            actor=actor,
            action="location.registered",
            entity="location",
            entity_id=location_id,
            detail={"code": code.strip().upper(), "kind": kind.value},
        )
        return organisation.get_location_by_id(conn, location_id)


def register_carrier(db: Database, *, actor: str, code: str, name: str) -> dict[str, Any]:
    """Create a shipping line."""
    with db.transaction() as conn:
        carrier_id = organisation.create_carrier(conn, code=code, name=name)
        audit.record(
            conn,
            actor=actor,
            action="carrier.registered",
            entity="carrier",
            entity_id=carrier_id,
            detail={"code": code.strip().upper()},
        )
        return organisation.get_carrier_by_id(conn, carrier_id)


def register_customer(
    db: Database,
    *,
    actor: str,
    code: str,
    name: str,
    billing_email: str | None = None,
    payment_terms_days: int | None = None,
    discount_bp: int = 0,
    credit_limit_cents: int | None = None,
    claim_window_days: int | None = None,
    vat_bp: int = 0,
    vat_number: str = "",
    interest_bp: int = 0,
    interest_grace_days: int = 0,
    segment: str = "",
) -> dict[str, Any]:
    """Create the party that pays demurrage and detention.

    Terms and limit left unsaid come from the segment's policy when the desk has
    written one, so a new customer starts on the trade's terms rather than on
    whatever the last person typed. Anything given wins over the policy.
    """
    from demurly.domain.segment_policies import DEFAULT_TERMS_DAYS, policy_for

    with db.transaction() as conn:
        policy = policy_for(conn, segment) or {}
        terms = (
            int(payment_terms_days)
            if payment_terms_days is not None
            else int(policy.get("payment_terms_days", DEFAULT_TERMS_DAYS))
        )
        limit = (
            int(credit_limit_cents)
            if credit_limit_cents is not None
            else int(policy.get("credit_limit_cents", 0))
        )
        claim = (
            int(claim_window_days)
            if claim_window_days is not None
            else int(policy.get("claim_window_days", 0))
        )
        customer_id = organisation.create_customer(
            conn,
            code=code,
            name=name,
            billing_email=billing_email,
            payment_terms_days=terms,
            discount_bp=discount_bp,
            credit_limit_cents=limit,
            claim_window_days=claim,
            vat_bp=vat_bp,
            vat_number=vat_number,
            interest_bp=interest_bp,
            interest_grace_days=interest_grace_days,
            segment=segment,
        )
        audit.record(
            conn,
            actor=actor,
            action="customer.registered",
            entity="customer",
            entity_id=customer_id,
            detail={
                "code": code.strip().upper(),
                "terms_days": terms,
                "from_policy": bool(policy),
            },
        )
        return organisation.get_customer_by_id(conn, customer_id)


def register_container_type(
    db: Database, *, actor: str, code: str, name: str, nominal_teu: int
) -> dict[str, Any]:
    """Create an equipment type such as 40HC."""
    with db.transaction() as conn:
        type_id = equipment.create_container_type(
            conn, code=code, name=name, nominal_teu=nominal_teu
        )
        audit.record(
            conn,
            actor=actor,
            action="container_type.registered",
            entity="container_type",
            entity_id=type_id,
            detail={"code": code.strip().upper(), "teu": nominal_teu},
        )
        return equipment.get_container_type_by_id(conn, type_id)


def register_container(
    db: Database,
    *,
    actor: str,
    number: str,
    type_code: str,
    carrier_code: str,
    owner_code: str | None = None,
) -> dict[str, Any]:
    """Validate a container number and register the equipment."""
    checked = normalise_container_number(number)
    with db.transaction() as conn:
        container_type = equipment.get_container_type(conn, type_code)
        carrier = organisation.get_carrier(conn, carrier_code)
        owner = None if owner_code is None else organisation.get_customer(conn, owner_code)
        container_id = equipment.create_container(
            conn,
            number=checked,
            type_id=int(container_type["id"]),
            carrier_id=int(carrier["id"]),
            status=ContainerStatus.IN_TRANSIT,
            owner_customer_id=None if owner is None else int(owner["id"]),
        )
        audit.record(
            conn,
            actor=actor,
            action="container.registered",
            entity="container",
            entity_id=container_id,
            detail={"number": checked, "type": container_type["code"], "carrier": carrier["code"]},
        )
        return equipment.get_container(conn, checked)


def update_customer_terms(
    db: Database,
    *,
    actor: str,
    code: str,
    name: str | None = None,
    billing_email: str | None = None,
    payment_terms_days: int | None = None,
    discount_bp: int | None = None,
    credit_limit_cents: int | None = None,
    claim_window_days: int | None = None,
    vat_bp: int | None = None,
    vat_number: str | None = None,
    interest_bp: int | None = None,
    interest_grace_days: int | None = None,
    segment: str | None = None,
    active: bool | None = None,
) -> dict[str, Any]:
    """Change a customer's commercial terms and audit what changed."""
    with db.transaction() as conn:
        customer = organisation.get_customer(conn, code)
        before = {
            key: customer[key]
            for key in (
                "name",
                "billing_email",
                "payment_terms_days",
                "discount_bp",
                "credit_limit_cents",
                "claim_window_days",
                "vat_bp",
                "vat_number",
                "interest_bp",
                "interest_grace_days",
                "segment",
                "active",
            )
        }
        organisation.update_customer(
            conn,
            int(customer["id"]),
            name=name,
            billing_email=billing_email,
            payment_terms_days=payment_terms_days,
            discount_bp=discount_bp,
            credit_limit_cents=credit_limit_cents,
            claim_window_days=claim_window_days,
            vat_bp=vat_bp,
            vat_number=vat_number,
            interest_bp=interest_bp,
            interest_grace_days=interest_grace_days,
            segment=segment,
            active=active,
        )
        updated = organisation.get_customer_by_id(conn, int(customer["id"]))
        changed = {
            key: {"from": before[key], "to": updated[key]}
            for key in before
            if before[key] != updated[key]
        }
        audit.record(
            conn,
            actor=actor,
            action="customer.updated",
            entity="customer",
            entity_id=int(customer["id"]),
            detail={"code": customer["code"], "changed": changed},
        )
        return updated


def retire_customer(
    db: Database,
    *,
    actor: str,
    code: str,
    reason: str,
) -> dict[str, Any]:
    """Take a customer off the book, once there is nothing of theirs left open.

    A retired customer drops out of the reports that only walk the active book, so
    retiring an account that still owes money or still holds a cheque is not a tidy
    up: it is the debt disappearing from the ageing while the money is still owed.
    The refusal names what is open, because the person doing the retiring is the
    one who can close it.
    """
    from demurly.domain.money import format_cents
    from demurly.store import cheques as cheques_store
    from demurly.store import instalments as plans_store
    from demurly.store import invoice_balances, receipts

    justification = reason.strip()
    if not justification:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "a retirement needs a reason; pass --reason", field="reason"
        )
    with db.transaction() as conn:
        customer = organisation.get_customer(conn, code)
        if not int(customer["active"]):
            raise DemurlyError(
                ErrorCode.TRANSITION_BLOCKED,
                f"{customer['code']} is already off the book",
                field="customer",
            )
        customer_id = int(customer["id"])
        outstanding = invoice_balances.outstanding_cents(conn, customer_id)
        credits = receipts.credit_balance_cents(conn, customer_id)
        held = cheques_store.held_totals(conn).get(customer_id, {"cheques": 0})
        plans = [
            plan
            for plan in plans_store.list_plans(conn, open_only=True)
            if str(plan["customer_code"]).upper() == str(customer["code"]).upper()
        ]
        open_items = []
        if outstanding:
            open_items.append(f"owes {format_cents(outstanding)}")
        if credits:
            open_items.append(f"holds {format_cents(credits)} in credit")
        if int(held["cheques"]):
            open_items.append(f"has {int(held['cheques'])} cheque(s) in the drawer")
        if plans:
            open_items.append(f"has {len(plans)} plan(s) running")
        if open_items:
            raise DemurlyError(
                ErrorCode.TRANSITION_BLOCKED,
                f"{customer['code']} cannot come off the book: {'; '.join(open_items)}",
                field="customer",
            )
        organisation.update_customer(
            conn,
            customer_id,
            name=None,
            billing_email=None,
            payment_terms_days=None,
            discount_bp=None,
            credit_limit_cents=None,
            active=False,
        )
        audit.record(
            conn,
            actor=actor,
            action="customer.retired",
            entity="customer",
            entity_id=customer_id,
            detail={"code": customer["code"], "reason": justification},
        )
        return {
            "customer": customer["code"],
            "active": False,
            "reason": justification,
        }
