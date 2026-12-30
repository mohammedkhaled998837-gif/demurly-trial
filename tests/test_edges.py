"""Edge paths: module entry point, health refusal, dispute views and date helpers."""

from __future__ import annotations

import subprocess
import sys
from datetime import date

import pytest

from conftest import World, ship
from demurly.domain.admin import require_healthy
from demurly.domain.bookings import close_booking
from demurly.domain.dates import is_before, overlapping, period_end
from demurly.domain.disputes import dispute_view, open_dispute, open_disputes
from demurly.domain.identifiers import normalise_reference, optional_text
from demurly.domain.importexport import table_counts
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.tariff_admin import revise_tariff
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def test_python_dash_m_runs_the_cli() -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "demurly", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0
    assert "Demurrage and detention" in completed.stdout


def test_require_healthy_passes_on_a_fresh_ledger(db: Database) -> None:
    require_healthy(db)


def test_require_healthy_refuses_a_tampered_ledger(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    db.connection.execute("UPDATE invoices SET total_cents = total_cents + 1")
    with pytest.raises(DemurlyError) as caught:
        require_healthy(db)
    assert caught.value.code is ErrorCode.BACKUP_INTEGRITY


def test_audit_coverage_flags_an_unaudited_entity(db: Database, world: World) -> None:
    from demurly.domain.admin import diagnose

    ship(db, world)
    db.connection.execute("DELETE FROM audit_log")
    report = diagnose(db)
    broken = [check["check"] for check in report["checks"] if not check["ok"]]
    assert "audit coverage" in broken


def test_dispute_views_expose_the_period(db: Database, world: World) -> None:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    dispute = open_dispute(
        db, actor="desk", period_id=int(period["id"]), opened_on="2026-01-21", reason="claim"
    )
    view = dispute_view(db, int(dispute["id"]))
    assert view["period"]["id"] == period["id"]
    assert [row["id"] for row in open_disputes(db)] == [dispute["id"]]


def test_date_helpers_bound_periods_and_overlap() -> None:
    assert period_end(date(2026, 1, 1), 31) == date(2026, 1, 31)
    assert overlapping(date(2026, 1, 1), date(2026, 1, 10), date(2026, 1, 10), date(2026, 1, 20))
    assert not overlapping(date(2026, 1, 1), date(2026, 1, 9), date(2026, 1, 10), date(2026, 1, 20))
    assert is_before(date(2026, 1, 1), date(2026, 1, 2))
    with pytest.raises(DemurlyError) as caught:
        period_end(date(2026, 1, 1), 0)
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_identifier_edges() -> None:
    assert optional_text("  note  ", field="note") == "note"
    with pytest.raises(DemurlyError) as caught:
        normalise_reference("BL 1", field="bl")
    assert caught.value.code is ErrorCode.INVALID_VALUE
    with pytest.raises(DemurlyError) as caught:
        normalise_reference("x" * 50, field="bl")
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_table_counts_lists_every_entity(db: Database, world: World) -> None:
    counts = table_counts(db.connection)
    assert counts["containers"] == 1
    assert counts["moves"] == 0


def test_a_booking_can_be_closed_by_force(db: Database, world: World) -> None:
    ship(db, world, empty_return=None)
    closed = close_booking(db, actor="desk", code=world.booking, closed_on="2026-01-25", force=True)
    assert closed["status"] == "closed"


def test_revising_a_missing_tariff_is_refused(db: Database, world: World) -> None:
    from demurly.domain.registry import register_container_type
    from demurly.specs.enums import DayBasis

    register_container_type(db, actor="setup", code="20GP", name="20ft general", nominal_teu=1)
    with pytest.raises(DemurlyError) as caught:
        revise_tariff(
            db,
            actor="setup",
            carrier_code=world.carrier,
            type_code="20GP",
            kind=ChargeKind.DETENTION,
            free_days=3,
            day_basis=DayBasis.CALENDAR,
            tiers=[{"from_day": 1, "to_day": None, "per_day_cents": 100}],
        )
    assert caught.value.code is ErrorCode.TARIFF_MISSING
