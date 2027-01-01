"""Period administration: what is in flight, what is void, what is repriced."""

from __future__ import annotations

from typing import Any

from demurly.domain.clock import price_clock, resolve_tariffs
from demurly.domain.period_admin import compute_period, remember_terms
from demurly.domain.tariffs import load_tiers
from demurly.specs.enums import ChargeKind, PeriodStatus
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, equipment, fragments, periods
from demurly.store.db import Database

_IN_FLIGHT = fragments.compose(
    """
    SELECT c.number AS container_number, b.code AS booking_code,
           m.kind AS last_move, m.occurred_on
    FROM containers c
    """,
    fragments.LATEST_MOVE_JOIN,
    """
    JOIN bookings b ON b.id = m.booking_id
    WHERE c.status IN ('discharged', 'gated_out')
    ORDER BY m.occurred_on
    """,
)


def clocks_in_flight(db: Database) -> list[dict[str, Any]]:
    """Containers whose newest move leaves a clock running."""
    conn = db.connection
    return [dict(row) for row in conn.execute(_IN_FLIGHT).fetchall()]


def compute_booking(db: Database, *, actor: str, booking_code: str) -> dict[str, Any]:
    """Price every clock on a booking, reporting the ones that cannot be priced yet."""
    conn = db.connection
    booking = equipment.get_booking(conn, booking_code)
    containers = [
        str(row["number"])
        for row in conn.execute(
            """
            SELECT DISTINCT c.number FROM moves m
            JOIN containers c ON c.id = m.container_id
            WHERE m.booking_id = :booking
            ORDER BY c.number
            """,
            {"booking": int(booking["id"])},
        ).fetchall()
    ]
    computed: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for number in containers:
        for kind in ChargeKind:
            try:
                period = compute_period(
                    db, actor=actor, container_number=number, booking_code=booking_code, kind=kind
                )
            except DemurlyError as error:
                skipped.append(
                    {
                        "container": number,
                        "kind": kind.value,
                        "code": error.code.code,
                        "detail": error.detail,
                    }
                )
                continue
            computed.append(
                {
                    "container": number,
                    "kind": kind.value,
                    "period_id": int(period["id"]),
                    "billable_days": int(period["billable_days"]),
                    "amount_cents": int(period["amount_cents"]),
                    "status": period["status"],
                }
            )
    return {
        "booking": booking["code"],
        "containers": containers,
        "computed": computed,
        "skipped": skipped,
        "ok": not skipped,
    }


def reprice_period(db: Database, *, actor: str, period_id: int) -> dict[str, Any]:
    """Recompute a stored period from its moves and the tariff in force now.

    Only a period the customer has not seen may move: once it sits on an invoice
    or carries an undecided dispute, the figures are already in someone's hands.
    """
    with db.transaction() as conn:
        period = periods.get_period(conn, period_id)
        if period["status"] == PeriodStatus.VOID.value:
            raise DemurlyError(
                ErrorCode.PERIOD_STATE,
                f"period #{period_id} is void and cannot be repriced",
                field="period",
            )
        invoiced = conn.execute(
            "SELECT invoice_id FROM invoice_lines WHERE period_id = :id", {"id": period_id}
        ).fetchone()
        if invoiced is not None:
            raise DemurlyError(
                ErrorCode.PERIOD_STATE,
                f"period #{period_id} is on invoice #{invoiced['invoice_id']}. "
                "For a wrong move use move list then move correct --id ID "
                "--on DAY --reason REASON --actor CLERK.",
                field="period",
            )
        pending = conn.execute(
            "SELECT id FROM disputes WHERE period_id = :id AND status = :status",
            {"id": period_id, "status": "open"},
        ).fetchone()
        if pending is not None:
            raise DemurlyError(
                ErrorCode.OPEN_DISPUTE,
                f"period #{period_id} has an undecided dispute #{pending['id']}",
                field="period",
            )
        container = equipment.get_container(conn, str(period["container_number"]))
        booking = equipment.get_booking(conn, str(period["booking_code"]))
        kind = ChargeKind.parse(period["charge_kind"], field="charge_kind")
        pricing = price_clock(conn, container=container, booking=booking, kind=kind)
        carrier_tariff, _ = resolve_tariffs(
            conn, container=container, booking=booking, kind=kind, on=pricing.window.start_on
        )
        status = PeriodStatus.CLOSED if pricing.billable_days else PeriodStatus.NO_CHARGE
        before = int(period["amount_cents"])
        periods.update_period_pricing(
            conn,
            period_id=period_id,
            tariff_id=int(carrier_tariff["id"]),
            customer_tariff_id=pricing.customer_tariff_id,
            start_on=pricing.window.start_on.isoformat(),
            end_on=pricing.window.end_on.isoformat(),
            elapsed_days=pricing.elapsed_days,
            free_days=pricing.free_days,
            billable_days=pricing.billable_days,
            amount_cents=pricing.amount_cents,
            status=status,
        )
        remember_terms(conn, period_id, pricing)
        audit.record(
            conn,
            actor=actor,
            action="period.repriced",
            entity="charge_period",
            entity_id=period_id,
            detail={
                "container": period["container_number"],
                "kind": kind.value,
                "before_cents": before,
                "after_cents": pricing.amount_cents,
                "tariff_source": pricing.tariff_source,
            },
        )
        return period_view(db, period_id)


def period_view(db: Database, period_id: int) -> dict[str, Any]:
    """One charge period with the tariff terms that priced it."""
    from demurly.store import waivers

    conn = db.connection
    period = periods.get_period(conn, period_id)
    tariff = conn.execute("SELECT * FROM period_terms WHERE period_id=?", (period_id,)).fetchone()
    tiers = load_tiers(tariff["tiers_json"]) if tariff["tiers_json"] else []
    return {
        "period": period,
        "tariff": {
            "free_days": int(period["free_days"]),
            "day_basis": tariff["day_basis"],
            "tiers": [tier.as_dict() for tier in tiers],
        },
        "waivers": waivers.waivers_for_period(conn, period_id),
        "waived_cents": waivers.waived_cents_for_period(conn, period_id),
        "disputes": [
            {"id": row["id"], "status": row["status"], "waiver_cents": row["waiver_cents"]}
            for row in conn.execute(
                "SELECT id, status, waiver_cents FROM disputes WHERE period_id = :id ORDER BY id",
                {"id": period_id},
            ).fetchall()
        ],
    }
