"""A container comes back for another trip, and every trip bills its own customer."""

from __future__ import annotations

import json
import shlex
from datetime import datetime, timezone

import pytest

from conftest import World
from demurly.cli.main import main
from demurly.store import db as clock
from demurly.store.db import Database

BOX = "CSQU3054383"


@pytest.fixture
def desk(db: Database, world: World, capsys, monkeypatch):
    """Run one command line on a given day, returning its JSON or its refusal."""

    def command(day: str, text: str, *, fail: bool = False):
        moment = datetime.fromisoformat(day).replace(hour=9, tzinfo=timezone.utc)
        monkeypatch.setattr(clock, "now", lambda: moment)
        capsys.readouterr()
        code = main(["--db", str(db.path), *([] if fail else ["--json"]), *shlex.split(text)])
        captured = capsys.readouterr()
        if fail:
            assert code != 0, (text, captured)
            return captured.out + captured.err
        assert code == 0, (text, captured)
        return json.loads(captured.out)

    command("2026-01-01", "customer add --code NORD --name Nord --terms 30 --actor setup")
    return command


def book(desk, code: str, customer: str, day: str) -> None:
    desk(
        day,
        f"booking open --code {code} --customer {customer} --carrier MAEU --bl BL-{code} "
        f"--vessel Star --voyage 1 --opened {day} --actor setup",
    )


def move(desk, booking: str, kind: str, day: str, *, fail: bool = False):
    return desk(
        day,
        f"move record --container {BOX} --booking {booking} --kind {kind} "
        f"--location EGALY --on {day} --actor gate",
        fail=fail,
    )


def compute(desk, booking: str, kind: str, day: str):
    return desk(
        day, f"clock compute --container {BOX} --booking {booking} --kind {kind} --actor desk"
    )


def test_a_move_stays_on_the_booking_of_its_discharge(desk) -> None:
    book(desk, "OTHER", "NORD", "2026-01-02")
    move(desk, "BKG-1", "discharge", "2026-01-05")
    refused = move(desk, "OTHER", "gate_out", "2026-01-12", fail=True)
    assert "--booking BKG-1" in refused
    move(desk, "BKG-1", "gate_out", "2026-01-12")
    assert "--booking BKG-1" in move(desk, "OTHER", "empty_return", "2026-01-30", fail=True)
    bill = "invoice create --customer NORD --issued 2026-02-01 --actor desk"
    compute(desk, "BKG-1", "demurrage", "2026-02-01")
    desk("2026-02-01", bill, fail=True)


def test_a_returned_box_makes_a_second_trip_for_another_customer(desk) -> None:
    for kind, day in (
        ("discharge", "2026-01-05"),
        ("gate_out", "2026-01-12"),
        ("empty_return", "2026-01-20"),
    ):
        move(desk, "BKG-1", kind, day)
    first = compute(desk, "BKG-1", "demurrage", "2026-01-20")
    book(desk, "TRIP-2", "NORD", "2026-02-08")
    assert "precedes" in move(desk, "TRIP-2", "discharge", "2026-01-15", fail=True)
    move(desk, "TRIP-2", "discharge", "2026-02-10")
    # The first booking is finished, whatever the box does now.
    desk("2026-02-11", "booking close --code BKG-1 --closed 2026-02-11 --actor desk")
    move(desk, "TRIP-2", "gate_out", "2026-02-17")
    second = compute(desk, "TRIP-2", "demurrage", "2026-02-17")
    assert second["billable_days"] == first["billable_days"] == 2
    bill = desk("2026-02-20", "invoice create --customer NORD --issued 2026-02-20 --actor desk")
    assert bill["subtotal"] == "30.00"
    refusal = desk(
        "2026-02-21", f"container retire --number {BOX} --reason sold --actor desk", fail=True
    )
    assert "TRIP-2" in refusal
    assert all(row["ok"] for row in desk("2026-02-21", "doctor")["checks"])


def test_the_newest_move_can_be_taken_back(desk) -> None:
    move(desk, "BKG-1", "discharge", "2026-01-05")
    move(desk, "BKG-1", "gate_out", "2026-01-12")
    period = compute(desk, "BKG-1", "demurrage", "2026-01-12")
    remove = "move remove --reason 'wrong box' --actor desk --id "
    assert "move remove --id 2" in desk("2026-01-13", remove + "1", fail=True)
    void = f"clock void --period {period['id']}"
    assert void in desk("2026-01-13", remove + "2", fail=True)
    desk("2026-01-13", f"{void} --reason 'wrong box' --actor desk")
    assert desk("2026-01-13", remove + "2")["container_status"] == "discharged"
    move(desk, "BKG-1", "gate_out", "2026-01-13")
    assert compute(desk, "BKG-1", "demurrage", "2026-01-13")["billable_days"] == 3
    entry = next(row for row in desk("2026-01-13", "audit list") if row["action"] == "move.removed")
    assert "wrong box" in str(entry)


def test_nothing_is_taken_off_a_bill_before_it_exists(desk) -> None:
    move(desk, "BKG-1", "discharge", "2026-01-05")
    move(desk, "BKG-1", "gate_out", "2026-01-12")
    compute(desk, "BKG-1", "demurrage", "2026-01-12")
    desk("2026-02-03", "invoice create --customer ACME --issued 2026-02-03 --actor desk")
    credit = (
        "invoice credit --number INV-2026-00001 --amount 10 --reason goodwill "
        "--actor chief --issued "
    )
    write_off = credit.replace("credit", "write-off", 1).replace("--issued", "--written-on")
    for command, option in ((credit, "--issued"), (write_off, "--written-on")):
        refused = desk("2026-02-05", command + "2026-01-20", fail=True)
        assert f"Use {option} 2026-02-03 or later" in refused
        assert "ISO" in desk("2026-02-05", command + "2026-W06-2", fail=True)
    window = "report revenue --from 2026-01-01 --to 2026-01-31"
    assert "-10.00" not in str(desk("2026-02-05", window))
    desk("2026-02-05", credit + "2026-02-03")


def test_a_new_price_waits_for_the_clocks_that_start_after_it(desk) -> None:
    move(desk, "BKG-1", "discharge", "2026-01-05")
    move(desk, "BKG-1", "gate_out", "2026-01-12")
    revise = (
        "tariff revise --carrier MAEU --type 40HC --kind demurrage --free-days 5 --basis calendar "
        '--tiers \'[{"from_day":1,"per_day_cents":30000}]\' --actor desk'
    )
    # Typed in January for February, then the January box is priced late.
    assert desk("2026-01-25", revise + " --from 2026-02-01")["from"] == "2026-02-01"
    assert compute(desk, "BKG-1", "demurrage", "2026-02-02")["amount_cents"] == 3000
    move(desk, "BKG-1", "empty_return", "2026-02-02")
    for code, arrives, leaves in (
        ("LAST", "2026-02-03", "2026-02-10"),
        ("NEXT", "2026-02-11", "2026-02-18"),
    ):
        book(desk, code, "NORD", arrives)
        move(desk, code, "discharge", arrives)
        move(desk, code, "gate_out", leaves)
        assert compute(desk, code, "demurrage", leaves)["amount_cents"] == 60000
        move(desk, code, "empty_return", leaves)
    assert "--from 2026-02-01 or later" in desk(
        "2026-02-20", revise + " --from 2026-01-01", fail=True
    )
    # The stored terms are the ones the box was billed on, so a correction uses them too.
    desk("2026-02-20", "invoice create --customer ACME --issued 2026-02-20 --actor desk")
    fixed = desk("2026-02-20", "move correct --id 2 --on 2026-01-13 --reason ticket --actor desk")
    assert fixed["clocks"][0]["difference"] == "15.00"


def test_an_agreement_starts_and_ends_on_its_own_days(desk) -> None:
    terms = (
        "--customer ACME --type 40HC --kind demurrage --free-days 5 --basis calendar "
        '--tiers \'[{"from_day":1,"per_day_cents":100}]\' --actor desk'
    )
    desk("2026-01-02", f"tariff negotiate {terms} --from 2026-01-10")
    amounts = []
    for trip, (arrives, leaves) in enumerate(
        (("2026-01-09", "2026-01-16"), ("2026-01-17", "2026-01-24"), ("2026-02-02", "2026-02-09"))
    ):
        code = f"T-{trip}"
        book(desk, code, "ACME", arrives)
        move(desk, code, "discharge", arrives)
        if trip == 1:
            retire = "tariff retire --customer ACME --type 40HC --kind demurrage --actor desk"
            desk("2026-01-20", retire + " --from 2026-02-01")
        move(desk, code, "gate_out", leaves)
        amounts.append(compute(desk, code, "demurrage", leaves)["amount_cents"])
        move(desk, code, "empty_return", leaves)
    assert amounts == [3000, 200, 3000]


def test_the_gate_log_import_says_why_a_line_was_refused(desk, tmp_path) -> None:
    book(desk, "NEXT", "NORD", "2026-01-05")
    log = tmp_path / "gate.csv"
    log.write_text(
        "container,booking,kind,location,occurred_on,note\n"
        "CSQU3054383,BKG-1,discharge,EGALY,2026-01-05,\n"
        "CSQU3054383,NEXT,gate_out,EGALY,2026-01-10,\n"
        "CSQU3054383,BKG-1,gate_out,EGALY,2026-01-12,\n",
        encoding="utf-8",
    )
    answer = desk("2026-01-15", f"import moves --file {log.as_posix()} --actor gate", fail=True)
    assert "line 3\tDEMU-2002" in answer
    assert "BKG-1" in answer
    assert compute(desk, "BKG-1", "demurrage", "2026-01-15")["amount_cents"] == 3000
