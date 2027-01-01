"""One month end through the commands a desk types, with every figure worked out by hand."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from demurly.cli.main import main
from demurly.store import db as clock

BOX = "MSKU1000079"
OTHER = "CSQU3054383"
OLD = '[{"from_day":1,"to_day":5,"per_day_cents":1500},{"from_day":6,"per_day_cents":3000}]'
NEW = '[{"from_day":1,"to_day":5,"per_day_cents":2000},{"from_day":6,"per_day_cents":3000}]'
OWN = '[{"from_day":1,"per_day_cents":1000}]'


class Desk:
    """A ledger, a calendar day and the command line."""

    def __init__(
        self, path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.path, self.monkeypatch, self.capsys = path, monkeypatch, capsys

    def on(self, day: str) -> None:
        now = datetime.fromisoformat(f"{day}T09:00:00+00:00").astimezone(timezone.utc)
        self.monkeypatch.setattr(clock, "now", lambda: now)

    def text(self, *words: str) -> tuple[int, str]:
        self.capsys.readouterr()
        try:
            code = main(["--db", str(self.path), *words])
        except SystemExit as stop:
            code = int(stop.code or 0)
        shown = self.capsys.readouterr()
        return code, shown.out + shown.err

    def json(self, *words: str) -> Any:
        code, shown = self.text("--json", *words)
        assert shown.lstrip()[:1] in "[{", (code, shown)
        return json.loads(shown)

    def do(self, *words: str) -> Any:
        code, shown = self.text("--json", *words)
        assert code == 0, shown
        return json.loads(shown)

    def move(self, box: str, kind: str, day: str) -> None:
        place = "DEPOT" if kind == "empty_return" else "NLRTM"
        self.do(
            *f"move record --container {box} --booking B1 --kind {kind} --location {place}".split(),
            *f"--on {day} --actor gate".split(),
        )

    def price(self) -> None:
        self.text("clock", "compute-booking", "--booking", "B1", "--actor", "desk")


@pytest.fixture
def desk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Desk:
    """One customer at 20% tax, two boxes, five free days and a booking."""
    made = Desk(tmp_path / "desk.db", monkeypatch, capsys)
    made.on("2026-11-01")
    for line in (
        "init",
        "location add --code NLRTM --name Rotterdam --kind port --actor ops",
        "location add --code DEPOT --name Depot --kind depot --actor ops",
        "carrier add --code MAEU --name Line --actor ops",
        "type add --code 40HC --name Cube --teu 2 --actor ops",
        "customer add --code ACME --name Acme --terms 30 --vat-rate 20 --actor credit",
        f"container add --number {BOX} --type 40HC --carrier MAEU --actor ops",
        f"container add --number {OTHER} --type 40HC --carrier MAEU --actor ops",
        "booking open --code B1 --customer ACME --carrier MAEU --bl BL-1 --vessel S --voyage 1 "
        "--opened 2026-11-01 --actor ops",
    ):
        made.do(*line.split())
    for kind, free in (("demurrage", "5"), ("detention", "30")):
        made.do(
            *f"tariff add --carrier MAEU --type 40HC --kind {kind} --free-days {free}".split(),
            *("--basis", "calendar", "--tiers", OLD, "--actor", "pricing"),
        )
    return made


def revise(desk: Desk) -> None:
    """From 15 December four free days at 20.00 instead of five at 15.00."""
    desk.do(
        *[
            "tariff",
            "revise",
            "--carrier",
            "MAEU",
            "--type",
            "40HC",
            "--kind",
            "demurrage",
            "--free-days",
            "4",
        ],
        *("--basis", "calendar", "--tiers", NEW, "--from", "2026-12-15", "--actor", "pricing"),
    )


def packed(desk: Desk, month: str) -> dict[str, str]:
    pack = desk.do("report", "monthly", "--month", month)
    return {row["charge_kind"]: row["amount"] for row in pack["periods"]}


def test_a_charge_across_a_month_end_is_in_the_pack_of_the_month_it_closed(desk: Desk) -> None:
    desk.on("2026-12-31")
    desk.move(BOX, "discharge", "2026-11-25")
    desk.move(BOX, "gate_out", "2026-12-08")
    desk.move(OTHER, "discharge", "2026-11-02")
    desk.move(OTHER, "gate_out", "2026-11-08")
    desk.price()
    # 25 Nov up to 8 Dec is 13 days, 8 after the free ones: 5 x 15.00 + 3 x 30.00.
    assert packed(desk, "2026-12") == {"demurrage": "165.00"}
    # 2 up to 8 Nov is 6 days, 1 after the free ones.
    assert packed(desk, "2026-11") == {"demurrage": "15.00"}


@pytest.mark.parametrize("billed", [False, True])
def test_a_corrected_first_day_takes_the_price_of_the_real_day(desk: Desk, billed: bool) -> None:
    revise(desk)
    desk.on("2026-12-31")
    desk.move(BOX, "discharge", "2026-12-16")
    desk.move(BOX, "gate_out", "2026-12-26")
    desk.price()
    if billed:
        desk.do("invoice", "run", "--issued", "2026-12-31", "--actor", "billing")
    correct = f"move correct --container {BOX} --booking B1 --kind discharge --reason slip"
    there = desk.do(*correct.split(), "--on", "2026-12-14", "--actor", "supervisor")
    # Typed wrong: 10 days less 4 at the new price, 5 x 20.00 + 30.00 = 130.00.
    # Typed right: 12 days less 5 at the old price, 5 x 15.00 + 2 x 30.00 = 135.00.
    first = there["clocks"][0]
    assert (first["days"], first["previous"], first["amount"]) == (7, "130.00", "135.00")
    back = desk.do(*correct.split(), "--on", "2026-12-16", "--actor", "supervisor")
    assert back["clocks"][0]["amount"] == "130.00"
    if billed:
        assert first["difference"] == "6.00"
        assert back["clocks"][0]["difference"] == "-6.00"


def test_a_corrected_first_day_keeps_the_free_days_the_booking_was_granted(desk: Desk) -> None:
    revise(desk)
    desk.on("2026-12-31")
    grant = "booking free-days --code B1 --kind demurrage --days 2 --reason goodwill"
    desk.do(*grant.split(), "--actor", "supervisor")
    desk.move(BOX, "discharge", "2026-12-16")
    desk.move(BOX, "gate_out", "2026-12-26")
    desk.price()
    correct = f"move correct --container {BOX} --booking B1 --kind discharge --reason slip"
    fixed = desk.do(*correct.split(), "--on", "2026-12-14", "--actor", "supervisor")
    # 12 days less 5 and the 2 granted: 5 x 15.00.
    assert fixed["clocks"][0]["amount"] == "75.00"


def test_a_corrected_last_day_keeps_the_price_of_the_first(desk: Desk) -> None:
    revise(desk)
    desk.on("2026-12-31")
    desk.move(BOX, "discharge", "2026-12-13")
    desk.move(BOX, "gate_out", "2026-12-20")
    desk.price()
    correct = f"move correct --container {BOX} --booking B1 --kind gate_out --reason slip"
    fixed = desk.do(*correct.split(), "--on", "2026-12-21", "--actor", "supervisor")
    assert fixed["clocks"][0]["amount"] == "45.00"


def late_bill(desk: Desk) -> None:
    """A bill of 18.00 with tax, due 8 December, and one of 198.00 that is not due yet."""
    desk.on("2026-11-08")
    desk.move(OTHER, "discharge", "2026-11-02")
    desk.move(OTHER, "gate_out", "2026-11-08")
    desk.price()
    desk.do("invoice", "run", "--issued", "2026-11-08", "--actor", "billing")
    desk.on("2026-12-31")
    desk.move(BOX, "discharge", "2026-11-25")
    desk.move(BOX, "gate_out", "2026-12-08")
    desk.price()
    desk.do("invoice", "run", "--issued", "2026-12-31", "--actor", "billing")


def test_the_allowance_is_the_same_wherever_it_is_printed(desk: Desk) -> None:
    late_bill(desk)
    day = ("--as-of", "2026-12-31")
    answers = {
        "provision": desk.do("report", "provision", *day)["provision"],
        "customer": desk.do("report", "provision", "--customer", "ACME", *day)["provision"],
        "ageing": desk.do("report", "ageing", *day)["provision"]["provision"],
        "other bands": desk.do("report", "ageing", "--buckets", "15,45", *day)["provision"][
            "provision"
        ],
        "statement": desk.do("statement", "--customer", "ACME", *day)["provision"],
        "pack": desk.do("report", "monthly", "--month", "2026-12")["provision"]["provision"],
    }
    # 1% of 216.00, the bill that is not due yet included.
    assert set(answers.values()) == {"2.16"}, answers


def test_the_price_list_shows_today_and_what_comes(desk: Desk) -> None:
    desk.on("2026-12-13")
    revise(desk)

    def listed(*more: str) -> list[tuple[Any, ...]]:
        return [
            (row["status"], row["valid_from"], row["valid_to"], row["free_days"])
            for row in desk.do("tariff", "list", *more)
            if row["charge_kind"] == "demurrage"
        ]

    now, later = (None, "2026-12-14", 5), ("2026-12-15", None, 4)
    assert listed() == [("in force", *now), ("starts later", *later)]
    desk.on("2026-12-15")
    assert listed() == [("in force", *later)]
    assert listed("--all") == [("ended", *now), ("in force", *later)]


def test_a_price_agreed_or_retired_ahead_says_so(desk: Desk) -> None:
    key = ["--customer", "ACME", "--type", "40HC", "--kind", "demurrage", "--actor", "pricing"]
    desk.do(
        *("tariff", "negotiate", *key, "--free-days", "10", "--basis", "calendar"),
        *("--tiers", OWN, "--from", "2027-03-10"),
    )

    def listed() -> list[tuple[Any, ...]]:
        rows = desk.do("tariff", "negotiated")
        return [(row["status"], row["valid_from"], row["valid_to"]) for row in rows]

    assert listed() == [("starts later", "2027-03-10", None)]
    desk.on("2027-03-20")
    desk.do("tariff", "retire", *key, "--from", "2027-04-01")
    assert listed() == [("in force", "2027-03-10", "2027-03-31")]
    desk.on("2027-04-01")
    assert listed() == []


def test_a_reminder_names_the_money_the_customer_already_has_here(desk: Desk) -> None:
    late_bill(desk)
    paid = (
        "payment record --customer ACME --received 2026-12-31 --method bank_transfer --reference T1"
    )
    bill = ("--amount", "18.00", "--invoice", "INV-2026-00001")
    desk.do(*paid.split(), *bill, "--actor", "cashier")
    correct = f"move correct --container {OTHER} --booking B1 --kind gate_out --reason slip"
    desk.do(*correct.split(), "--on", "2026-11-07", "--actor", "supervisor")
    desk.on("2027-02-05")
    line = "ACME has 18.00 on account. Use payment settle --customer ACME --actor CLERK."
    for report in ("dunning", "overdue"):
        _code, shown = desk.text("report", report, "--as-of", "2027-02-05")
        assert line in shown
    row = desk.do("report", "dunning", "--as-of", "2027-02-05")["customers"][0]
    assert (row["outstanding"], row["on_account"]) == ("198.00", "18.00")
    desk.on("2027-03-10")
    assert line in desk.text("report", "call-list", "--as-of", "2027-03-10")[1]
    desk.do("payment", "settle", "--customer", "ACME", "--actor", "cashier")
    _code, shown = desk.text("report", "dunning", "--as-of", "2027-03-10")
    assert "180.00" in shown
    assert "payment settle" not in shown


def test_a_cheque_that_comes_back_after_it_cleared_is_a_returned_cheque(desk: Desk) -> None:
    late_bill(desk)
    desk.do(
        *[
            "cheque",
            "add",
            "--customer",
            "ACME",
            "--reference",
            "C1",
            "--amount",
            "18.00",
            "--due-on",
            "2026-12-31",
        ],
        *("--actor", "cashier"),
    )
    desk.do("cheque", "clear", "--id", "1", "--actor", "cashier")
    desk.on("2027-01-12")
    december = desk.do("report", "drawer", "--as-of", "2026-12-31")
    code, refusal = desk.text("cheque", "bounce", "--id", "1", "--reason", "x", "--actor", "c")
    assert code == 1
    assert "payment reverse --id 1 --reversed-on 2027-01-12" in refusal
    desk.do(
        *["payment", "reverse", "--id", "1", "--reversed-on", "2027-01-12", "--actor", "cashier"],
        *("--reason", "no funds"),
    )
    assert desk.do("cheque", "list")["cheques"][0]["status"] == "bounced"
    assert desk.do("report", "cheque-bounces")["amount"] == "18.00"
    flow = {row["month"]: row for row in desk.do("report", "cheque-flow")["months"]}
    assert flow["2026-12"]["cleared_amount"] == "18.00"
    assert flow["2027-01"]["bounced_amount"] == "18.00"
    assert flow["2027-01"]["held_amount"] == "0.00"
    assert desk.do("report", "drawer", "--as-of", "2026-12-31") == december
    desk.do("cheque", "redeposit", "--id", "1", "--due-on", "2027-01-12", "--actor", "cashier")
    desk.do("cheque", "clear", "--id", "1", "--actor", "cashier")
    owed = desk.do("statement", "--customer", "ACME", "--as-of", "2027-01-12")["outstanding"]
    assert owed == "198.00"


def test_the_same_credit_note_twice_needs_a_word(desk: Desk) -> None:
    late_bill(desk)
    note = (
        *[
            "invoice",
            "credit",
            "--number",
            "INV-2026-00002",
            "--issued",
            "2026-12-31",
            "--amount",
            "12.00",
        ],
        *("--reason", "rate agreed lower", "--actor", "billing"),
    )
    desk.do(*note)
    code, refusal = desk.text(*note)
    assert code != 0
    assert "--again" in refusal
    assert desk.do(*note, "--again")["credited_cents"] == 2400
