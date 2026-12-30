"""The accrual report: what the equipment still out is costing today."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.accrual import accrual
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def test_a_container_still_at_the_terminal_accrues_demurrage(db: Database, world: World) -> None:
    """Five free days from the discharge, then a day rate until it is gated out."""
    ship(db, world, gate_out=None, empty_return=None)
    payload = accrual(db, as_of="2026-01-15")
    assert payload["count"] == 1
    clock = payload["clocks"][0]
    assert clock["charge_kind"] == "demurrage"
    assert clock["opened_on"] == "2026-01-05"
    assert clock["days_open"] == 10
    assert clock["free_days"] == 5
    assert clock["billable_days"] == 5
    assert int(clock["accrued_cents"]) > 0
    assert payload["demurrage"] == clock["accrued"]
    assert payload["detention"] == "0.00"


def test_a_container_out_of_the_port_accrues_detention(db: Database, world: World) -> None:
    """Two clocks run on one box: the terminal one closed, the depot one did not."""
    ship(db, world, empty_return=None)
    payload = accrual(db, as_of="2026-01-25")
    assert payload["count"] == 1
    clock = payload["clocks"][0]
    assert clock["charge_kind"] == "detention"
    assert clock["opened_on"] == "2026-01-12"
    assert clock["days_open"] == 13


def test_a_closed_cycle_accrues_nothing(db: Database, world: World) -> None:
    """Both clocks closed means both periods belong to the unbilled report instead."""
    ship(db, world)
    payload = accrual(db, as_of="2026-02-01")
    assert payload["count"] == 0
    assert payload["accrued"] == "0.00"


def test_the_report_can_answer_for_one_kind(db: Database, world: World) -> None:
    """A controller looking at detention only does not want the terminal clock."""
    ship(db, world, empty_return=None)
    payload = accrual(db, as_of="2026-01-25", kind="detention")
    assert payload["count"] == 1
    assert accrual(db, as_of="2026-01-25", kind="demurrage")["count"] == 0


def test_an_unknown_kind_is_refused(db: Database, world: World) -> None:
    """The report answers for the two clocks this ledger keeps."""
    with pytest.raises(DemurlyError) as refused:
        accrual(db, as_of="2026-01-25", kind="storage")
    assert refused.value.code is ErrorCode.INVALID_VALUE


def test_the_accrual_rolls_up_per_account(db: Database, world: World) -> None:
    """The number a controller takes into a call is the account's, not the box's."""
    ship(db, world, empty_return=None)
    payload = accrual(db, as_of="2026-01-25")
    row = payload["by_customer"][0]
    assert row["customer"] == world.customer
    assert row["containers"] == 1
    assert row["accrued"] == payload["clocks"][0]["accrued"]
    assert row["oldest_days"] == 13


def test_the_report_is_on_the_command_surface(db: Database, world: World) -> None:
    """The parser takes the report, and the day it reports to is the one asked for."""
    from demurly.cli.main import main

    ship(db, world, empty_return=None)
    assert main(["--db", str(db.path), "report", "accrual", "--as-of", "2026-01-25"]) == 0
    assert (
        main(
            [
                "--db",
                str(db.path),
                "--json",
                "report",
                "accrual",
                "--as-of",
                "2026-01-25",
                "--kind",
                "detention",
                "--by-customer",
            ]
        )
        == 0
    )


def test_the_accrual_can_be_narrowed_to_the_old_boxes(db: Database, world: World) -> None:
    """A controller looking at the boxes nobody collected does not want the new ones."""
    ship(db, world, empty_return=None)
    assert accrual(db, as_of="2026-01-25", min_days=30)["count"] == 0
    assert accrual(db, as_of="2026-02-25", min_days=30)["count"] == 1


def test_the_accrual_rolls_up_per_container_type(db: Database, world: World) -> None:
    """The type is what the tariff is keyed on, so it is what the money follows."""
    ship(db, world, empty_return=None)
    payload = accrual(db, as_of="2026-01-25")
    row = payload["by_container_type"][0]
    assert row["container_type"] == world.type_code
    assert row["containers"] == 1
    assert row["accrued"] == payload["accrued"]


def test_the_new_flags_reach_the_command_surface(db: Database, world: World) -> None:
    """The parser takes the narrowing and the type rollup."""
    from demurly.cli.main import main

    ship(db, world, empty_return=None)
    assert (
        main(
            [
                "--db",
                str(db.path),
                "report",
                "accrual",
                "--as-of",
                "2026-01-25",
                "--by-type",
                "--min-days",
                "2",
            ]
        )
        == 0
    )


def test_the_accrual_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """The file is what a controller takes into a customer meeting."""
    from demurly.domain.csv_export_registers import export_accrual

    ship(db, world, empty_return=None)
    target = tmp_path / "accrual.csv"
    result = export_accrual(db, path=target, as_of="2026-01-25")
    assert result["rows"] == 1
    assert result["accrued"] != "0.00"
    lines = target.read_text(encoding="utf-8").strip().splitlines()
    assert lines[0].startswith("container,container_type,booking,customer")
    assert len(lines) == 2


def test_the_accrual_rolls_up_per_booking(db: Database, world: World) -> None:
    """One booking can hold several boxes, and the desk asks for the booking."""
    ship(db, world, empty_return=None)
    payload = accrual(db, as_of="2026-01-25")
    row = payload["by_booking"][0]
    assert row["booking"] == world.booking
    assert row["customer"] == world.customer
    assert row["containers"] == 1
    assert row["accrued"] == payload["accrued"]


def test_the_booking_rollup_reaches_the_parser(db: Database, world: World) -> None:
    """The flag is on the command, not only in the function."""
    from demurly.cli.main import main

    ship(db, world, empty_return=None)
    assert (
        main(
            [
                "--db",
                str(db.path),
                "report",
                "accrual",
                "--as-of",
                "2026-01-25",
                "--by-booking",
            ]
        )
        == 0
    )


def test_the_accrual_rolls_up_per_carrier(db: Database, world: World) -> None:
    """The carrier's free time is what set the clock going."""
    ship(db, world, empty_return=None)
    payload = accrual(db, as_of="2026-01-25")
    row = payload["by_carrier"][0]
    assert row["carrier"] == world.carrier
    assert row["containers"] == 1
    assert row["accrued_cents"] == payload["accrued_cents"]


def test_the_carrier_view_reaches_the_parser(db: Database, world: World) -> None:
    from demurly.cli.main import main

    ship(db, world, empty_return=None)
    assert (
        main(["--db", str(db.path), "report", "accrual", "--as-of", "2026-01-25", "--by-carrier"])
        == 0
    )
