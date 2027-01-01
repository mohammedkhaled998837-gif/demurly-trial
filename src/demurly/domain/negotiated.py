"""Negotiated customer tariffs: the rates agreed with one shipper.

A carrier publishes one demurrage table per container type, and a large shipper
negotiates better terms on top of it. The negotiated table is not a replacement
for the published one: the published table stays as the fallback and as the row a
charge period records, while the negotiated table changes the terms for that
customer's bookings only. Retiring a negotiated table leaves the periods already
priced with it exactly as they were.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.tariffs import parse_tiers, serialise_tiers, validate_free_days
from demurly.specs.enums import ChargeKind, DayBasis
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, customer_tariffs, equipment, organisation, tariff_terms
from demurly.store.db import Database


def register_customer_tariff(
    db: Database,
    *,
    actor: str,
    customer_code: str,
    type_code: str,
    kind: ChargeKind,
    free_days: int,
    day_basis: DayBasis,
    tiers: list[dict[str, Any]],
    effective_on: str | None = None,
) -> dict[str, Any]:
    """Validate and register the negotiated terms for one customer and type."""
    validated = parse_tiers(tiers)
    with db.transaction() as conn:
        customer = organisation.get_customer(conn, customer_code)
        container_type = equipment.get_container_type(conn, type_code)
        tariff_id = customer_tariffs.create_customer_tariff(
            conn,
            customer_id=int(customer["id"]),
            container_type_id=int(container_type["id"]),
            charge_kind=kind,
            free_days=free_days,
            day_basis=day_basis,
            tiers_json=serialise_tiers(validated),
        )
        if effective_on is not None:
            tariff_terms.keep_terms(conn, tariff_terms.CUSTOMER, tariff_id, effective_on, active=0)
        audit.record(
            conn,
            actor=actor,
            action="customer_tariff.registered",
            entity="customer_tariff",
            entity_id=tariff_id,
            detail={
                "customer": customer["code"],
                "type": container_type["code"],
                "kind": kind.value,
                "free_days": free_days,
            },
        )
        return customer_tariffs.get_customer_tariff(conn, tariff_id)


def revise_customer_tariff(
    db: Database,
    *,
    actor: str,
    customer_code: str,
    type_code: str,
    kind: ChargeKind,
    free_days: int,
    day_basis: DayBasis,
    tiers: list[dict[str, Any]],
    effective_on: str | None = None,
) -> dict[str, Any]:
    """Replace the terms of a negotiated tariff that already exists."""
    validated = parse_tiers(tiers)
    with db.transaction() as conn:
        customer = organisation.get_customer(conn, customer_code)
        container_type = equipment.get_container_type(conn, type_code)
        tariff = customer_tariffs.find_customer_tariff(
            conn,
            customer_id=int(customer["id"]),
            container_type_id=int(container_type["id"]),
            charge_kind=kind,
            active_only=False,
        )
        if tariff is None:
            raise DemurlyError(
                ErrorCode.TARIFF_MISSING,
                f"no negotiated tariff exists for {customer['code']}, "
                f"{container_type['code']} and {kind.value}",
                field="tariff",
            )
        validate_free_days(free_days)
        since = tariff_terms.keep_terms(
            conn, tariff_terms.CUSTOMER, int(tariff["id"]), effective_on
        )
        conn.execute(
            """
            UPDATE customer_tariffs
            SET free_days = :free, day_basis = :basis, tiers_json = :tiers, active = 1
            WHERE id = :id
            """,
            {
                "free": free_days,
                "basis": day_basis.value,
                "tiers": serialise_tiers(validated),
                "id": int(tariff["id"]),
            },
        )
        audit.record(
            conn,
            actor=actor,
            action="customer_tariff.revised",
            entity="customer_tariff",
            entity_id=int(tariff["id"]),
            detail={
                "customer": customer["code"],
                "type": container_type["code"],
                "kind": kind.value,
                "free_days": free_days,
                "from": since,
            },
        )
        return {**customer_tariffs.get_customer_tariff(conn, int(tariff["id"])), "from": since}


def retire_customer_tariff(
    db: Database,
    *,
    actor: str,
    customer_code: str,
    type_code: str,
    kind: ChargeKind,
    effective_on: str | None = None,
) -> dict[str, Any]:
    """Retire negotiated terms so bookings fall back to the published table."""
    with db.transaction() as conn:
        customer = organisation.get_customer(conn, customer_code)
        container_type = equipment.get_container_type(conn, type_code)
        tariff = customer_tariffs.find_customer_tariff(
            conn,
            customer_id=int(customer["id"]),
            container_type_id=int(container_type["id"]),
            charge_kind=kind,
        )
        if tariff is None:
            raise DemurlyError(
                ErrorCode.TARIFF_MISSING,
                f"no negotiated tariff exists for {customer['code']}, "
                f"{container_type['code']} and {kind.value}",
                field="tariff",
            )
        since = tariff_terms.keep_terms(
            conn, tariff_terms.CUSTOMER, int(tariff["id"]), effective_on
        )
        customer_tariffs.set_customer_tariff_active(conn, tariff_id=int(tariff["id"]), active=False)
        audit.record(
            conn,
            actor=actor,
            action="customer_tariff.retired",
            entity="customer_tariff",
            entity_id=int(tariff["id"]),
            detail={
                "customer": customer["code"],
                "type": container_type["code"],
                "kind": kind.value,
                "from": since,
            },
        )
        return {**customer_tariffs.get_customer_tariff(conn, int(tariff["id"])), "from": since}
