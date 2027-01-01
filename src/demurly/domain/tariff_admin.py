"""Tariff registration: the published table a carrier prices its clocks from."""

from __future__ import annotations

from typing import Any

from demurly.domain.tariffs import parse_tiers, serialise_tiers, validate_free_days
from demurly.specs.enums import ChargeKind, DayBasis
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, equipment, organisation, tariff_terms, tariffs
from demurly.store.db import Database


def register_tariff(
    db: Database,
    *,
    actor: str,
    carrier_code: str,
    type_code: str,
    kind: ChargeKind,
    free_days: int,
    day_basis: DayBasis,
    tiers: list[dict[str, Any]],
) -> dict[str, Any]:
    """Validate a tier table and register the tariff that prices one clock."""
    validated = parse_tiers(tiers)
    with db.transaction() as conn:
        carrier = organisation.get_carrier(conn, carrier_code)
        container_type = equipment.get_container_type(conn, type_code)
        tariff_id = tariffs.create_tariff(
            conn,
            carrier_id=int(carrier["id"]),
            container_type_id=int(container_type["id"]),
            charge_kind=kind,
            free_days=free_days,
            day_basis=day_basis,
            tiers_json=serialise_tiers(validated),
        )
        audit.record(
            conn,
            actor=actor,
            action="tariff.registered",
            entity="tariff",
            entity_id=tariff_id,
            detail={
                "carrier": carrier["code"],
                "type": container_type["code"],
                "kind": kind.value,
                "free_days": free_days,
            },
        )
        return tariffs.get_tariff(conn, tariff_id)


def revise_tariff(
    db: Database,
    *,
    actor: str,
    carrier_code: str,
    type_code: str,
    kind: ChargeKind,
    free_days: int,
    day_basis: DayBasis,
    tiers: list[dict[str, Any]],
    effective_on: str | None = None,
) -> dict[str, Any]:
    """Replace the terms of an existing tariff for the clocks that start from a day on."""
    validated = parse_tiers(tiers)
    with db.transaction() as conn:
        carrier = organisation.get_carrier(conn, carrier_code)
        container_type = equipment.get_container_type(conn, type_code)
        tariff = tariffs.find_tariff(
            conn,
            carrier_id=int(carrier["id"]),
            container_type_id=int(container_type["id"]),
            charge_kind=kind,
        )
        if tariff is None:
            raise DemurlyError(
                ErrorCode.TARIFF_MISSING,
                f"no tariff exists for {carrier['code']}, "
                f"{container_type['code']} and {kind.value}",
                field="tariff",
            )
        validate_free_days(free_days)
        since = tariff_terms.keep_terms(conn, tariff_terms.CARRIER, int(tariff["id"]), effective_on)
        conn.execute(
            """
            UPDATE tariffs
            SET free_days = :free, day_basis = :basis, tiers_json = :tiers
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
            action="tariff.revised",
            entity="tariff",
            entity_id=int(tariff["id"]),
            detail={"free_days": free_days, "basis": day_basis.value, "from": since},
        )
        return {**tariffs.get_tariff(conn, int(tariff["id"])), "from": since}
