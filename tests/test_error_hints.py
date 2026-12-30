"""Every refusal says what to try next, not only that it refused."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import HINTS, DemurlyError, ErrorCode
from demurly.store.db import Database


def test_every_code_in_the_catalogue_has_a_hint() -> None:
    missing = [code.code for code in ErrorCode if code.code not in HINTS]
    assert missing == []


def test_every_hint_points_at_an_action() -> None:
    vague = [code for code, hint in HINTS.items() if len(hint.split()) < 3]
    assert vague == []


def test_a_refusal_carries_its_hint_without_being_asked(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    with pytest.raises(DemurlyError) as caught:
        compute_period(
            db,
            actor="desk",
            container_number=world.container,
            booking_code=world.booking,
            kind=ChargeKind.DEMURRAGE,
        )
    assert caught.value.code is ErrorCode.PERIOD_OVERLAP
    assert caught.value.hint is not None
    assert "reprice" in caught.value.hint


def test_an_explicit_hint_wins_over_the_catalogue() -> None:
    error = DemurlyError(ErrorCode.NOT_FOUND, "no such booking", hint="try booking list")
    assert error.hint == "try booking list"


def test_the_cli_prints_the_hint_with_the_refusal(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    from test_cli import run

    code, _out, err = run(capsys, "--db", str(tmp_path / "absent.db"), "container", "list")
    assert code == 2
    assert "DEMU-1012" in err
    assert "hint:" in err


def test_an_open_dispute_reports_how_long_it_has_waited(db: Database, world: World) -> None:
    from demurly.domain import reporting
    from demurly.domain.disputes import open_dispute

    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    open_dispute(
        db,
        actor="desk",
        period_id=int(period["id"]),
        opened_on="2026-01-25",
        reason="the gate-out time is wrong",
    )
    payload = reporting.disputes(db, as_of="2026-02-24")
    assert payload["oldest_open_days"] == 30
    assert payload["open"][0]["container"] == world.container
    assert payload["open"][0]["opened_by"] == "desk"
