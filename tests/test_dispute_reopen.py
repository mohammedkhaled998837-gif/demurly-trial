"""Putting a withdrawn dispute back in the queue."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.disputes import decide_dispute, open_dispute, reopen_dispute
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, DisputeStatus
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import periods
from demurly.store.db import Database


def _dispute(db: Database, world: World, *, decision: DisputeStatus | None = None) -> int:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    dispute = open_dispute(
        db,
        actor="desk",
        period_id=int(period["id"]),
        opened_on="2026-01-21",
        reason="carrier delay in releasing the delivery order",
    )
    if decision is not None:
        decide_dispute(
            db,
            actor="supervisor",
            dispute_id=int(dispute["id"]),
            decision=decision,
            decided_on="2026-01-25",
        )
    return int(dispute["id"])


def test_a_withdrawn_dispute_can_come_back(db: Database, world: World) -> None:
    """A customer who finds the delivery order should get an answer, not silence."""
    dispute_id = _dispute(db, world, decision=DisputeStatus.WITHDRAWN)
    reopened = reopen_dispute(
        db,
        actor="supervisor",
        dispute_id=dispute_id,
        reason="customer produced the delivery order",
        reopened_on="2026-02-01",
    )
    assert reopened["status"] == "open"
    assert reopened["decided_on"] is None
    assert "delivery order" in str(reopened["note"])


def test_reopening_freezes_the_period_again(db: Database, world: World) -> None:
    """The clock cannot be billed while the question is open again."""
    dispute_id = _dispute(db, world, decision=DisputeStatus.WITHDRAWN)
    reopened = reopen_dispute(
        db,
        actor="supervisor",
        dispute_id=dispute_id,
        reason="new evidence",
        reopened_on="2026-02-01",
    )
    assert reopened["period_id"]
    period = periods.get_period(db.connection, int(reopened["period_id"]))
    assert period["status"] == "disputed"


def test_a_rejected_dispute_is_not_reopened(db: Database, world: World) -> None:
    """A decision on the merits stands; only a withdrawal goes back in the queue."""
    dispute_id = _dispute(db, world, decision=DisputeStatus.REJECTED)
    with pytest.raises(DemurlyError) as refusal:
        reopen_dispute(
            db,
            actor="supervisor",
            dispute_id=dispute_id,
            reason="second look",
            reopened_on="2026-02-01",
        )
    assert refusal.value.code == ErrorCode.DISPUTE_STATE


def test_the_reopen_reaches_the_parser(db: Database, world: World) -> None:
    dispute_id = _dispute(db, world, decision=DisputeStatus.WITHDRAWN)
    assert (
        main(
            [
                "--db",
                str(db.path),
                "dispute",
                "reopen",
                "--id",
                str(dispute_id),
                "--reason",
                "new evidence",
                "--actor",
                "supervisor",
            ]
        )
        == 0
    )
