"""Exercise the desk through the command parser on known dates."""

from __future__ import annotations

import json
import shlex
from datetime import datetime, timezone
from pathlib import Path

import pytest

from conftest import World, ship
from demurly.cli.main import main
from demurly.store import db as clock
from demurly.store.db import Database


def on(monkeypatch: pytest.MonkeyPatch, day: str) -> None:
    moment = datetime.fromisoformat(day).replace(tzinfo=timezone.utc)
    monkeypatch.setattr(clock, "now", lambda: moment)


@pytest.fixture
def desk(db: Database, world: World, capsys):
    def command(text: str, *, fail: bool = False, ledger: Path | None = None):
        args = ["--db", str(ledger or db.path), "--json", *shlex.split(text)]
        capsys.readouterr()
        code = main(args)
        captured = capsys.readouterr()
        if fail:
            assert code != 0, (text, captured)
            return captured.err
        assert code == 0, (text, captured)
        return json.loads(captured.out)

    return command


DEM = "clock compute --container CSQU3054383 --booking BKG-1 --kind demurrage --actor desk"
DET = DEM.replace("demurrage", "detention")
BILL = "invoice create --customer ACME --issued 2026-01-24 --actor desk"
GATE = "move correct --id 2 --actor review --reason ticket --on "
REV = "report revenue --from 2026-01-01 --to 2026-01-31"
VAT = "report vat --from 2026-01-01 --to 2026-01-31"
PAY = "payment record --customer ACME --method cash --actor till --received "
REVISE = """tariff revise --carrier MAEU --type 40HC --kind demurrage --free-days 5
    --basis calendar --tiers '[{"from_day":1,"per_day_cents":13000}]' --actor desk"""
JANUARY = REVISE + " --from 2026-01-01"


def test_readme_quickstart(tmp_path, monkeypatch, capsys):
    text = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf8")
    script = (
        text.split("## Quickstart", 1)[1]
        .split("\x60\x60\x60bash", 1)[1]
        .split("\x60\x60\x60", 1)[0]
    )
    monkeypatch.chdir(tmp_path)
    output = []
    for line in script.replace("\\\n", " ").strip().splitlines():
        name, *args = shlex.split(line)
        assert name == "demurly"
        assert main(args) == 0, line
        output.append(capsys.readouterr().out)
    assert "2d\t30.00" in "".join(output)
    assert "days 4" in output[-3]
    assert "amount 60.00" in output[-3]
    assert "difference 30.00" in output[-3]
    assert "2026-01-12" in output[-2]
    assert "Gate ticket checked" in output[-2]
    assert output[-1].count("30.00") >= 2


def test_correct_both_clocks_paid_and_repeat(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-01-31")
    ship(db, world)
    desk("customer update --code ACME --discount-bp 1000 --vat-rate 10 --actor terms")
    desk(DEM)
    desk(DET)
    desk(BILL)
    # 30 + (4*20+35) less 10%, plus 10% VAT.
    desk(PAY + "2026-01-25 --amount 143.55 --reference R1")
    before = desk("statement --customer ACME --as-of 2026-01-31 --from 2026-01-01")
    assert desk(VAT)["total_vat"] == "13.05"
    on(monkeypatch, "2026-03-03")
    desk("booking close --code BKG-1 --closed 2026-03-01 --actor desk")
    desk("credit hold --customer ACME --on 2026-03-02 --reason check --actor controller")
    desk(REVISE)
    desk("customer update --code ACME --discount-bp 0 --vat-rate 20 --actor terms")
    corrected = desk(GATE + "2026-01-14")
    first, second = corrected["clocks"]
    assert (first["clock"], first["days"], first["difference"]) == ("demurrage", 4, "29.70")
    assert (second["clock"], second["amount"], second["difference"]) == (
        "detention",
        "60.00",
        "-54.45",
    )
    assert second["released"] == "54.45"
    assert desk(VAT)["total_vat"] == "13.05"
    assert desk("report vat --from 2026-03-01 --to 2026-03-31")["total_vat"] == "-2.25"
    assert desk("statement --customer ACME --as-of 2026-01-31 --from 2026-01-01") == before
    again = desk(GATE + "2026-01-12")["clocks"]
    assert [r["difference"] for r in again] == ["-29.70", "54.45"]
    moves = desk("move list")
    assert moves[1]["recorded_by"] == "gatehouse"
    assert [r["occurred_on"] for r in moves[1]["changes"]] == ["2026-01-14", "2026-01-12"]
    assert all(r["actor"] == "review" and r["reason"] == "ticket" for r in moves[1]["changes"])
    assert desk("doctor")["ok"]


def test_gate_in_order_and_zero_transitions(desk, db, world):
    ship(db, world, empty_return=None)
    base = "move record --booking BKG-1 --container CSQU3054383 --location EGALY --actor gate "
    desk(base + "--kind gate_in --on 2026-01-15")
    desk(base + "--kind empty_return --on 2026-01-20")
    desk(DEM)
    desk(DET)
    message = desk(GATE + "2026-01-21", fail=True)
    assert "gate_in" in message
    assert "empty_return" in message
    assert "move correct" in message
    assert desk(GATE.replace("--id 2", "--id 3") + "2026-01-16")["clocks"] == []
    assert desk(GATE.replace("--id 2", "--id 4") + "2026-01-16")["clocks"][0]["amount"] == "20.00"
    change = GATE.replace("--id 2", "--id 1")
    assert desk(change + "2026-01-07")["clocks"][0]["status"] == "no_charge"
    assert desk(change + "2026-01-05")["clocks"][0]["amount"] == "30.00"
    assert desk(BILL)["total"] == "50.00"


def test_the_move_list_reads_its_corrections_as_a_person_would(desk, db, world, capsys):
    from demurly.cli.main import main

    ship(db, world)
    desk(GATE + "2026-01-13")
    desk(GATE + "2026-01-11")
    capsys.readouterr()
    assert main(["--db", str(db.path), "move", "list"]) == 0
    answer = capsys.readouterr().out
    assert "2026-01-12 to 2026-01-13 by review: ticket; 2026-01-13 to 2026-01-11 by" in answer
    assert "{" not in answer


def test_goodwill_and_decision_are_kept(desk, db, world):
    ship(db, world)
    desk(DEM)
    desk("clock waive --id 1 --on 2026-01-21 --amount 5 --reason service --actor desk")
    desk("dispute open --period 1 --opened 2026-01-21 --reason late --actor claims")
    assert "dispute decide" in desk(GATE + "2026-01-14", fail=True)
    desk("dispute decide --id 1 --decision upheld --decided 2026-01-22 --waiver 10 --actor review")
    assert desk(BILL)["total"] == "15.00"
    result = desk(GATE + "2026-01-14")["clocks"][0]
    assert result["waiver_kept"] == "15.00"
    assert result["disputes_kept"] == ["upheld"]
    assert result["amount"] == "45.00"
    assert result["difference"] == "30.00"
    assert desk(GATE + "2026-01-09")["clocks"][0]["difference"] == "-45.00"
    assert desk(GATE + "2026-01-12")["clocks"][0]["difference"] == "15.00"


def add_box(desk, code: str, index: int):
    from demurly.domain.containers import check_digit

    prefix = f"CSQU{index:06d}"
    box = prefix + str(check_digit(prefix))
    desk(f"container add --number {box} --type 40HC --carrier MAEU --actor register")
    booking = f"BKG-{index}"
    desk(
        f"booking open --code {booking} --customer {code} --carrier MAEU --bl BL-{index} "
        "--vessel Trade --voyage 012W --opened 2026-01-01 --actor register"
    )
    for kind, day in [("discharge", "05"), ("gate_out", "12"), ("empty_return", "20")]:
        desk(
            f"move record --container {box} --booking {booking} --kind {kind} "
            f"--on 2026-01-{day} --location EGALY --actor gate"
        )
    for command in [DEM, DET]:
        desk(command.replace("CSQU3054383", box).replace("BKG-1", booking))


def january(db, capsys, path):
    """Compare exact stdout, and the CSV itself when the filename differs."""
    from demurly.cli.main import cli

    path.mkdir()
    results = {}
    commands = [
        "statement --customer ACME --as-of 2026-01-31",
        "statement --customer ACME --from 2026-01-01 --to 2026-01-31",
        "customer page --code ACME --as-of 2026-01-31",
        "booking show --code BKG-1 --accrual --as-of 2026-01-31",
        "clock list --from 2026-01-01 --to 2026-01-31",
    ]
    for group in ("report", "export"):
        for name, command in cli.commands[group].commands.items():
            opts = {p.name for p in command.params}
            text = f"{group} {name}"
            if "as_of" in opts:
                text += " --as-of 2026-01-31"
            elif "month" in opts:
                text += " --month 2026-01 --compare"
            elif "end_on" in opts:
                text += " --from 2026-01-01 --to 2026-01-31"
            else:
                continue
            if name == "interest":
                text += " --rate 10"
            if name == "statement":
                text += " --customer ACME"
            commands.append(text)
    for text in commands:
        target = path / (text.split()[1] + ".csv")
        args = ["--db", str(db.path), "--json", *text.split()]
        if text.startswith("export"):
            args += ["--file", str(target)]
        capsys.readouterr()
        status = main(args)
        capture = capsys.readouterr()
        assert status in (0, 1), (text, capture.err)
        assert capture.out, (text, capture.err)
        json.loads(capture.out)
        results[text] = target.read_bytes() if text.startswith("export") else capture.out
    assert len(results) >= 72
    return results


def test_january_stays_sent(db, world, desk, monkeypatch, capsys, tmp_path):
    on(monkeypatch, "2026-01-31")
    ship(db, world)
    desk("customer update --code ACME --vat-rate 10 --vat-number EG123456789 --actor terms")
    desk(DEM)
    desk(DET)
    desk("customer add --code BETA --name Freight --discount-bp 1000 --actor register")
    desk("customer add --code ZERO --name Port --actor register")
    add_box(desk, "BETA", 2)
    add_box(desk, "ZERO", 3)
    for i, code in enumerate(["ACME", "ACME", "BETA", "BETA", "ZERO"], 1):
        desk(BILL.replace("ACME", code) + f" --period {i} --number B{i}")
    desk(PAY + "2026-01-25 --amount 33 --invoice B1 --reference REC")
    desk(PAY + "2026-01-26 --amount 10 --invoice B2 --reference PART")
    assert desk(REV)["months"][0]["total"] == "320.00"
    assert desk(VAT)["total_vat"] == "14.50"
    before = january(db, capsys, tmp_path / "before")
    on(monkeypatch, "2026-03-01")
    desk(GATE + "2026-01-14")
    on(monkeypatch, "2026-03-02")
    desk("invoice void --number B3 --reason duplicate --actor desk")
    desk("invoice credit --number B4 --issued 2026-03-02 --amount 41 --reason goods --actor desk")
    on(monkeypatch, "2026-03-10")
    desk(
        "invoice write-off --number B5 --written-on 2026-03-03 --amount 7 "
        "--reason lost --actor review"
    )
    desk("payment reverse --id 2 --reversed-on 2026-03-04 --actor bank --reason bounce")
    desk("clock waive --id 6 --on 2026-03-05 --amount 8 --actor desk --reason service")
    desk("credit hold --customer ACME --on 2026-03-06 --reason check --actor review")
    desk(
        "customer update --code ACME --vat-rate 20 --vat-number EG111222333 "
        "--terms 45 --credit-limit 800 --interest-rate 12 --actor terms"
    )
    desk("booking close --code BKG-1 --closed 2026-03-08 --actor desk")
    desk(REVISE)
    desk("customer limit --code ACME --amount 900 --reason trade --actor terms")
    desk("customer update --code ACME --inactive --actor terms")
    desk("container retire --number CSQU3054383 --reason sold --actor desk")
    after = january(db, capsys, tmp_path / "after")
    different = [key for key in before if before[key] != after[key]]
    assert not different, different
    assert desk("report vat --from 2026-03-01 --to 2026-03-31")["total_vat"] == "-2.50"
    changes = desk("report monthly --month 2026-03")["movements"]
    assert {(r["day"], r["event"], r["amount"]) for r in changes} >= {
        ("2026-03-01", "invoice", "33.00"),
        ("2026-03-01", "credit_note", "-60.50"),
        ("2026-03-02", "void", "-27.00"),
        ("2026-03-02", "credit_note", "-41.00"),
        ("2026-03-03", "write_off", "-7.00"),
        ("2026-03-04", "return", "-10.00"),
        ("2026-03-05", "waiver", "-8.00"),
    }
    march = desk("report roll-forward --as-of 2026-03-31 --months 1")
    # 320 - 43 + 33 - 60.50 - 27 - 41 - 7 + 10
    assert (march["opening"], march["closing"], march["ties"]) == ("277.00", "184.50", True)
    assert desk("report write-offs --from 2026-03-03 --to 2026-03-03")["total"] == "7.00"
    assert desk("report collections --as-of 2026-03-04 --months 1")["collected"] == "-10.00"


def test_cash_reversal_and_deposit_are_separate_events(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-01-31")
    ship(db, world)
    desk(PAY + "2026-01-10 --amount 15 --reference DUP --allow-credit")
    reverse = "payment reverse --id 1 --reversed-on 2026-01-11 --actor bank --reason returned"
    desk(reverse)
    assert "already reversed" in desk(reverse, fail=True)
    desk(PAY + "2026-01-12 --amount 15 --reference CASH --allow-credit")
    desk(DEM)
    desk(BILL)
    assert "no credit" in desk("payment apply --id 1 --actor till", fail=True)
    assert desk("payment show --id 1")["available"] == "0.00"
    first = desk("statement --customer ACME --as-of 2026-01-31")
    assert (first["outstanding"], first["credit"]) == ("30.00", "15.00")
    on(monkeypatch, "2026-02-01")
    desk("payment apply --id 2 --actor till")
    assert desk("statement --customer ACME --as-of 2026-01-31") == first
    assert desk("report roll-forward --as-of 2026-02-01 --months 1")["closing"] == "15.00"
    on(monkeypatch, "2026-03-01")
    desk("payment unapply --id 2 --invoice INV-2026-00001 --reason wrong --actor till")
    assert desk("report roll-forward --as-of 2026-02-28 --months 1")["closing"] == "15.00"
    assert desk("report roll-forward --as-of 2026-03-01 --months 1")["closing"] == "30.00"


def test_two_payments_and_one_return_across_months(desk, db, world, monkeypatch):
    ship(db, world)
    desk(DEM)
    desk(BILL)
    on(monkeypatch, "2026-02-01")
    for day, amount, balance in [("2026-01-31", "10", "20.00"), ("2026-02-01", "7", "13.00")]:
        desk(PAY + day + f" --amount {amount} --reference R{amount}")
        assert desk(f"statement --customer ACME --as-of {day}")["outstanding"] == balance
    on(monkeypatch, "2026-03-01")
    desk("payment reverse --id 1 --reversed-on 2026-03-01 --actor bank --reason returned")
    ledger = desk("report roll-forward --as-of 2026-03-01 --months 3")
    assert [m["collected"] for m in ledger["months"]] == ["10.00", "7.00", "-10.00"]
    assert ledger["ties"]
    assert ledger["closing"] == "23.00"
    assert desk("statement --customer ACME --as-of 2026-03-01")["outstanding"] == "23.00"


def test_actual_days_and_forward_windows(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-01-31")
    ship(db, world)
    desk(DEM)
    assert desk("invoice preview --customer ACME --issued 2026-02-01")["total"] == "30.00"
    assert desk(REV)["months"] == []
    future = "2026-02-01"
    for cmd in (
        GATE + future,
        BILL.replace("2026-01-24", future),
        "clock waive --id 1 --amount 1 --reason late --actor desk --on " + future,
    ):
        assert "future" in desk(cmd, fail=True)
    desk(BILL)
    for cmd in (
        PAY + future + " --amount 1 --reference R",
        "invoice credit --number INV-2026-00001 --actor desk --reason wrong --amount 1 --issued "
        + future,
        "invoice write-off --number INV-2026-00001 --actor loss --reason bad "
        "--amount 1 --written-on " + future,
    ):
        assert "future" in desk(cmd, fail=True)
    for cmd in (
        "report vat",
        "report revenue",
        "report write-offs",
        "statement --customer ACME",
        "report statements",
        "clock list",
    ):
        assert "after" in desk(cmd + " --from 2026-02-01 --to 2026-01-31", fail=True)


def test_scope_and_backup(desk, db, world, tmp_path):
    ship(db, world)
    desk("customer add --code OTHER --name Shipping --vat-rate 10 --actor register")
    add_box(desk, "OTHER", 2)
    desk(DEM)
    desk(BILL)
    desk(BILL.replace("ACME", "OTHER"))
    for cmd in [
        VAT,
        REV + " --by-kind",
        "report collections --as-of 2026-02-01",
        "report roll-forward --as-of 2026-02-01",
        "report ageing --as-of 2026-02-01",
    ]:
        assert "OTHER" not in json.dumps(desk(cmd + " --customer ACME"))
    assert desk(VAT + " --customer ACME")["total_vat"] == "0.00"
    assert desk(VAT + " --customer OTHER")["total_vat"] == "14.50"
    target = tmp_path / "copy.db"
    archive = tmp_path / "copy.zip"
    desk(f'backup create --file "{archive}"')
    desk(f'restore --file "{archive}" --db "{target}"')
    for cmd in [VAT, REV, "report monthly --month 2026-01"]:
        assert desk(cmd) == desk(cmd, ledger=target)


def test_historical_run_uses_hold_day(desk, db, world):
    ship(db, world)
    desk(DEM)
    desk("credit hold --customer ACME --on 2026-03-01 --actor review --reason check")
    desk("customer update --code ACME --inactive --actor terms")
    desk("booking close --code BKG-1 --closed 2026-03-01 --actor desk")
    assert desk("invoice run --issued 2026-01-24 --actor desk")["total_cents"] == 3000


@pytest.mark.parametrize(
    ("date", "label"), [("20", "Different"), ("20", "Other"), ("19", "Earlier")]
)
def test_reissue_is_not_backdated(desk, db, world, monkeypatch, date, label):
    ship(db, world)
    desk(DEM)
    on(monkeypatch, "2026-11-20")
    desk(BILL.replace("2026-01-24", "2026-11-20"))
    on(monkeypatch, "2026-12-11")
    desk("invoice void --number INV-2026-00001 --reason wrong --actor desk")
    cmd = BILL.replace("2026-01-24", f"2026-11-{date}") + f" --number {label}"
    assert desk(cmd)["issued_on"] == "2026-12-11"
    assert desk("report revenue --from 2026-11-01 --to 2026-11-30")["months"][0]["total"] == "30.00"
    assert desk("report revenue --from 2026-12-11 --to 2026-12-11")["months"][0]["total"] == "0.00"


def test_march_to_april_sales_and_debt_age(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-03-31")
    desk(JANUARY.replace("13000", "10000"))
    desk(JANUARY.replace("demurrage", "detention").replace("13000", "10000"))
    ship(db, world, gate_out="2026-01-20", empty_return="2026-01-30")
    desk(DEM)
    desk(DET)
    cmd = BILL.replace("2026-01-24", "2026-03-01")
    assert desk(cmd + " --period 1 --number A")["total"] == "1000.00"
    assert desk(cmd + " --period 2 --number B")["total"] == "500.00"
    on(monkeypatch, "2026-04-10")
    desk("invoice void --number B --reason duplicate --actor desk")
    desk(REVISE)
    result = desk(GATE + "2026-01-18")
    assert result["clocks"][0]["difference"] == "-200.00"
    bridge = desk("report roll-forward --as-of 2026-04-30 --months 2")
    march, april = bridge["months"]
    assert march["closing"] == april["opening"] == "1500.00"
    assert (april["billed"], april["given_up"], april["closing"]) == ("-500.00", "200.00", "800.00")
    assert desk("report interest --rate 36.5 --as-of 2026-04-10")["total_interest"] == "8.00"
    assert desk(GATE + "2026-01-19")["clocks"][0]["difference"] == "100.00"
    assert desk("report interest --rate 36.5 --as-of 2026-04-10")["total_interest"] == "8.00"
    desk(PAY + "2026-03-25 --amount 5 --reference LATE --invoice A")
    assert desk("report roll-forward --as-of 2026-03-31 --months 1")["closing"] == "1495.00"


def test_late_promise_stays_in_morning_queue(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-01-31")
    ship(db, world)
    desk(DEM)
    desk(BILL)
    desk("promise add --invoice INV-2026-00001 --on 2026-02-02 --amount 12 --actor till")
    for day in ("2026-02-03", "2026-03-01"):
        on(monkeypatch, day)
        assert desk("doctor")["ok"]
        queue = desk("report worklist --as-of " + day)
        assert queue["late"] == 1
        assert queue["items"][0]["due_in_days"] < 0


def test_december_replacement_and_february_credit(desk, db, world, monkeypatch):
    ship(db, world)
    desk(JANUARY.replace("13000", "8000"))
    desk(DEM)
    on(monkeypatch, "2026-12-20")
    assert desk(BILL.replace("2026-01-24", "2026-12-20"))["total"] == "160.00"
    on(monkeypatch, "2027-01-04")
    desk("invoice void --number INV-2026-00001 --reason replace --actor desk")
    desk(BILL.replace("2026-01-24", "2027-01-04"))
    on(monkeypatch, "2027-02-02")
    desk(
        "invoice credit --number INV-2027-00001 --issued 2027-02-02 --amount 41 "
        "--reason adjustment --actor desk"
    )
    for start in ("2026-01-01", "2026-10-01", "2026-12-01"):
        assert (
            desk(f"report revenue --from {start} --to 2026-12-31")["customers"][0]["amount"]
            == "160.00"
        )
    jan, feb = desk("report revenue --from 2027-01-01 --to 2027-02-28")["months"]
    assert (jan["total"], feb["total"]) == ("0.00", "-41.00")
    assert desk("statement --customer ACME --as-of 2026-12-31")["outstanding"] == "160.00"
    assert desk("statement --customer ACME --as-of 2027-02-28")["outstanding"] == "119.00"


def test_ten_days_and_rate_change_on_paid_bill(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-01-31")
    desk(JANUARY.replace("13000", "10000"))
    ship(db, world, gate_out="2026-01-20", empty_return=None)
    desk(DEM)
    assert desk(BILL)["total"] == "1000.00"
    desk(PAY + "2026-01-30 --amount 1000 --reference FULL")
    on(monkeypatch, "2026-03-08")
    desk(REVISE)
    assert desk(GATE + "2026-01-20")["clocks"][0]["difference"] == "0.00"
    row = desk(GATE + "2026-01-19")["clocks"][0]
    assert (row["amount"], row["difference"], row["released"]) == ("900.00", "-100.00", "100.00")
    assert desk("payment show --id 1")["available"] == "100.00"
    assert desk(GATE + "2026-01-18")["clocks"][0]["difference"] == "-100.00"
    assert desk("payment show --id 1")["available"] == "200.00"
    assert desk(GATE + "2026-01-20")["clocks"][0]["difference"] == "200.00"
    assert desk("statement --customer ACME --as-of 2026-01-31")["credit"] == "0.00"
    assert desk(REV)["months"][0]["total"] == "1000.00"


def test_clean_and_broken_controls(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-01-31")
    ship(db, world)
    desk(DEM)
    desk(DET)
    desk("clock waive --id 1 --on 2026-01-21 --amount 5 --reason service --actor desk")
    desk(BILL + " --period 1")
    desk(BILL + " --period 2")
    desk(PAY + "2026-01-25 --amount 25 --reference FULL")
    desk(PAY + "2026-01-26 --amount 10 --reference PART")
    desk("customer update --code ACME --terms 45 --actor terms")
    for name in (
        "terms-mismatch",
        "terms-drift",
        "tariff-gaps",
        "tariff-zero-rates",
        "zero-billed",
        "stop-overlaps",
        "unbilled-age",
        "free-day-drift",
        "turn-drift",
        "turn-outliers",
        "stalled",
        "stale-tariffs",
        "invoice-outliers",
        "free-day-overrun",
        "plan-shortfall",
    ):
        report = desk("report " + name)
        assert report["count"] == 0, (name, report)
    assert desk("report overdue")["outstanding_cents"] == 0
    assert desk("report unpriced")["unpriced_count"] == 0
    unbilled = desk("report unbilled")
    assert unbilled["customers"][0]["unbilled"] == "0.00"
    assert unbilled["customers"][0]["invoiced"] == "140.00"
    assert unbilled["customers"][0]["waived"] == "5.00"
    assert desk("report late-claims")["count"] == 0
    assert desk("report limit-breaches")["count"] == 0
    assert desk("report hold-billing")["count"] == 0
    assert desk("doctor")["ok"]
    assert desk("report roll-forward --as-of 2026-01-31")["closing"] == "105.00"
    db.connection.execute("UPDATE invoices SET due_on='2026-01-25' WHERE id=1")
    assert desk("report terms-mismatch")["count"] == 1


def test_preview_and_taxable_extra_day_then_credit(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-01-31")
    desk(JANUARY.replace("13000", "10000"))
    desk("customer update --code ACME --vat-rate 10 --actor terms")
    ship(db, world)
    desk(DEM)
    commands = [
        VAT,
        REV,
        "report monthly --month 2026-01",
        "statement --customer ACME",
        "report ageing --as-of 2026-01-31",
        "report collections --as-of 2026-01-31",
    ]
    saved = [desk(c) for c in commands]
    assert desk("invoice preview --customer ACME --issued 2026-04-01")["total"] == "220.00"
    assert [desk(c) for c in commands] == saved
    desk(BILL)
    on(monkeypatch, "2026-03-10")
    desk("customer update --code ACME --vat-rate 20 --actor terms")
    change = desk(GATE + "2026-01-13")["clocks"][0]
    assert (change["difference"], change["vat"]) == ("110.00", "10.00")
    assert desk("report vat --from 2026-03-10 --to 2026-03-10")["total_vat"] == "10.00"
    assert desk(VAT)["total_vat"] == "20.00"
    for number, amount in [("INV-2026-00001", 220), (change["supplement"], 110)]:
        desk(
            f"invoice credit --number {number} --issued 2026-03-10 --amount {amount} "
            "--actor desk --reason full"
        )
    tax = desk("report vat --from 2026-01-01 --to 2026-03-31")
    assert tax["total_vat"] == "0.00"
    assert tax["customers"][0]["net"] == "0.00"


def test_barred_duplicates_on_short_and_long_days(desk, db, world):
    for day in ("2026-04-24", "2026-10-29"):
        cmd = PAY + day + f" --amount 15 --reference R-{day} --allow-credit"
        desk(cmd)
        assert "already received" in desk(cmd, fail=True)
        desk(cmd.replace("R-", "NEW-"))
    assert desk("report collections --as-of 2026-10-31 --months 7")["collected"] == "60.00"


def test_reversals_take_their_own_days(desk, db, world):
    ship(db, world)
    desk("customer update --code ACME --vat-rate 10 --actor terms")
    desk(DEM)
    desk(BILL)
    desk(
        "invoice credit --number INV-2026-00001 --issued 2026-01-26 --amount 11 "
        "--reason price --actor desk"
    )
    desk(
        "invoice write-off --number INV-2026-00001 --written-on 2026-01-27 "
        "--amount 5 --reason loss --actor review"
    )
    jan = desk(VAT)
    assert jan["total_vat"] == "2.00"
    for i, kind in enumerate(("credit", "write-off"), 1):
        desk(
            f"invoice reverse-{kind} --number INV-2026-00001 --reversed-on 2026-03-0{i} "
            "--reason mistake --actor review"
        )
    assert desk(VAT) == jan
    assert desk("report vat --from 2026-03-01 --to 2026-03-01")["total_vat"] == "1.00"
    assert desk("report write-offs --from 2026-03-02 --to 2026-03-02")["total"] == "-5.00"
    bridge = desk("report roll-forward --as-of 2026-03-31 --months 1")
    assert (bridge["opening"], bridge["closing"]) == ("17.00", "33.00")


def test_return_reopens_only_parts_settled_by_that_receipt(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-01-31")
    ship(db, world)
    desk(DEM)
    desk(BILL + " --number PLAN")
    desk("plan open --invoice PLAN --parts 2 --first-due 2026-02-01 --actor control")
    desk(PAY + "2026-01-30 --amount 15 --reference PART")
    jan = "statement --customer ACME --as-of 2026-01-31"
    before = desk(jan)
    assert before["on_plan"] == "15.00"
    on(monkeypatch, "2026-03-02")
    desk("payment reverse --id 1 --reversed-on 2026-03-01 --reason return --actor bank")
    assert desk(jan) == before
    march = desk(jan.replace("01-31", "03-01"))
    assert march["on_plan"] == "30.00"
    assert ("instalment_return", "-15.00") in [
        (m["event"], m["amount"]) for m in march["movements"]
    ]


def test_return_and_redeposit_are_not_two_receipts(desk, monkeypatch):
    on(monkeypatch, "2026-01-31")
    desk(
        "cheque add --customer ACME --received-on 2026-01-29 --due-on 2026-03-01 "
        "--amount 40 --reference TEST --actor till"
    )
    jan = "report cheques --as-of 2026-01-31"
    before = desk(jan)
    on(monkeypatch, "2026-03-03")
    desk("cheque bounce --id 1 --on 2026-03-01 --actor till --reason funds")
    desk("cheque redeposit --id 1 --on 2026-03-02 --due-on 2026-04-01 --actor till")
    assert desk(jan) == before
    flow = desk("report cheque-flow")
    assert (flow["received"], flow["bounced"], flow["held"]) == ("40.00", "40.00", "40.00")
    assert flow["months"][0]["bounced_amount"] == "0.00"
    assert flow["months"][1]["bounced_amount"] == "40.00"


def test_upgrade_recovers_void_and_unapplication_without_guessing(tmp_path, monkeypatch, capsys):
    path = tmp_path / "before.db"
    with monkeypatch.context() as patch:
        patch.setattr(clock, "MIGRATIONS", clock.MIGRATIONS[:27])
        patch.setattr(clock, "SCHEMA_VERSION", 27)
        old = Database.create(path)
        assert old.schema_version == 27
        with old.transaction() as conn:
            conn.execute("""INSERT INTO customers
                (code,name,billing_email,payment_terms_days,created_at,vat_bp)
                VALUES ('ACME','Port','',30,'2026-01-01',2000)""")
            conn.execute("""INSERT INTO invoices (number,customer_id,issued_on,due_on,status,
                subtotal_cents,discount_cents,total_cents,created_at,vat_cents)
                VALUES ('HIST',1,'2026-01-01','2026-01-31','void',3000,0,3300,'2026-01-01',300)""")
            conn.execute("""INSERT INTO payments
                (customer_id,received_on,amount_cents,method,reference,created_at)
                VALUES (1,'2026-01-10',1000,'cash','A','2026-01-10')""")
            for day, action, entity, detail in [
                ("01-01", "invoice.created", "invoice", {}),
                ("01-10", "payment.received", "payment", {}),
                (
                    "03-01",
                    "payment.unapplied",
                    "payment",
                    {"invoice": "HIST", "amount_cents": 1000},
                ),
                ("03-02", "invoice.voided", "invoice", {}),
                (
                    "03-03",
                    "customer.updated",
                    "customer",
                    {"changed": {"vat_bp": {"from": 1000, "to": 2000}}},
                ),
            ]:
                conn.execute(
                    """INSERT INTO audit_log(ts,actor,action,entity,entity_id,detail_json)
                    VALUES (?,'desk',?,?,1,?)""",
                    ("2026-" + day + "T09:00:00+00:00", action, entity, json.dumps(detail)),
                )
            conn.execute("""INSERT INTO invoices (number,customer_id,issued_on,due_on,status,
                subtotal_cents,discount_cents,total_cents,created_at)
                VALUES ('GAP',1,'2026-04-01','2026-05-01','void',500,0,500,'2026-04-01')""")
        old.close()

    def command(text):
        assert main(["--db", str(path), "--json", *text.split()]) == 0
        result = capsys.readouterr()
        assert "Missing audit dates for 1" in result.err
        return json.loads(result.out), result.err

    january, warning = command(VAT)
    assert "upgrade" in warning
    assert "28" in warning
    assert january["total_vat"] == "3.00"
    assert command("statement --customer ACME --as-of 2026-01-31")[0]["outstanding"] == "23.00"
    assert command("statement --customer ACME --as-of 2026-03-01")[0]["credit"] == "10.00"
    assert command("report vat --from 2026-03-01 --to 2026-03-31")[0]["total_vat"] == "-3.00"
    ledger = Database.open(path)
    assert ledger.connection.execute("SELECT vat_bp FROM invoices WHERE id=1").fetchone()[0] == 1000
    assert (
        ledger.connection.execute("SELECT voided_on FROM invoices WHERE id=2").fetchone()[0] is None
    )
    ledger.close()


def test_correction_lists_each_blocking_adjustment(desk, db, world):
    ship(db, world)
    desk(DEM)
    desk(BILL + " --number ADJ")
    desk("invoice credit --number ADJ --issued 2026-01-25 --amount 5 --actor desk --reason fee")
    desk(
        "invoice write-off --number ADJ --written-on 2026-01-26 --amount 6 "
        "--actor loss --reason debt"
    )
    message = desk(GATE + "2026-01-10", fail=True)
    assert "invoice reverse-credit --number ADJ" in message
    assert "invoice reverse-write-off --number ADJ" in message
    assert desk("move list")[1]["occurred_on"] == "2026-01-12"
    for kind in ("credit", "write-off"):
        desk(
            f"invoice reverse-{kind} --number ADJ --reversed-on 2026-02-01 "
            "--reason review --actor control"
        )
    assert desk(GATE + "2026-01-10")["clocks"][0]["difference"] == "-30.00"


def test_scoped_reports_ignore_other_customers(desk, db, world, capsys, tmp_path, monkeypatch):
    from demurly.cli.main import cli

    on(monkeypatch, "2026-03-31")
    ship(db, world)
    desk(DEM)
    desk(BILL + " --number SELF")

    def scoped():
        results = {}
        for group in ("report", "export"):
            for name, c in cli.commands[group].commands.items():
                if not any("--customer" in p.opts for p in c.params):
                    continue
                args = [group, name, "--customer", "ACME"]
                if name == "interest":
                    args.extend(["--rate", "10"])
                if any("--as-of" in p.opts for p in c.params):
                    args.extend(["--as-of", "2026-03-31"])
                if any("--from" in p.opts for p in c.params):
                    args.extend(["--from", "2026-01-01", "--to", "2026-03-31"])
                target = tmp_path / f"{name}-{len(list(tmp_path.glob('*.csv')))}.csv"
                if group == "export":
                    args.extend(["--file", str(target)])
                capsys.readouterr()
                status = main(["--db", str(db.path), "--json", *args])
                capture = capsys.readouterr()
                assert status in (0, 1), (args, capture.err)
                assert capture.out, (args, capture.err)
                results[group, name] = target.read_bytes() if group == "export" else capture.out
        return results

    before = scoped()
    desk("customer add --code OTHER --name Shipping --vat-rate 10 --actor register")
    add_box(desk, "OTHER", 2)
    desk(BILL.replace("ACME", "OTHER") + " --period 2 --number FOREIGN")
    desk(PAY.replace("ACME", "OTHER") + "2026-02-01 --amount 7 --reference FOREIGN")
    desk("credit hold --customer OTHER --on 2026-02-15 --actor control --reason check")
    desk(
        "cheque add --customer OTHER --reference FOREIGN --amount 5 "
        "--received-on 2026-03-01 --due-on 2026-04-01 --actor bank"
    )
    after = scoped()
    assert len(before) >= 67
    assert [key for key in before if before[key] != after[key]] == []


def test_replacing_the_period_and_a_separate_real_charge(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-11-20")
    ship(db, world)
    desk(DEM)
    bill = BILL.replace("2026-01-24", "2026-11-20")
    desk(bill + " --number EARLY")
    november = "report revenue --from 2026-11-01 --to 2026-11-30"
    sent = desk(november)
    pack = desk("report monthly --month 2026-11")
    on(monkeypatch, "2026-12-11")
    desk("invoice void --number EARLY --reason error --actor billing")
    desk("clock void --period 1 --reason day --actor billing")
    desk(GATE.replace("--id 2", "--id 1") + "2026-01-04")
    desk(DEM)
    replacement = desk(bill + " --number CORRECT")
    assert replacement["issued_on"] == "2026-12-11"
    assert desk(november) == sent
    assert desk("report monthly --month 2026-11") == pack
    assert desk("report revenue --from 2026-12-11 --to 2026-12-11")["months"][0]["total"] == "15.00"
    desk(DET)
    assert desk(bill + " --number INDEPENDENT")["issued_on"] == "2026-11-20"
    assert desk(november)["months"][0]["total"] == "145.00"


def test_negotiated_price_survives_retirement(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-01-31")
    ship(db, world)
    terms = REVISE.replace("revise --carrier MAEU", "negotiate --customer ACME")
    desk(terms.replace("13000", "10000"))
    desk(DEM)
    assert desk(BILL)["total"] == "200.00"
    on(monkeypatch, "2026-03-09")
    desk(terms.replace("negotiate", "renegotiate"))
    desk("tariff retire --customer ACME --type 40HC --kind demurrage --actor desk")
    assert desk("clock show --period 1")["tariff"]["tiers"][0]["per_day_cents"] == 10000
    assert desk(GATE + "2026-01-13")["clocks"][0]["difference"] == "100.00"
    assert desk(REV)["months"][0]["total"] == "200.00"


def test_future_move_interest_cheque_and_settlement_are_refused(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-01-31")
    ship(db, world, empty_return=None)
    desk(DEM)
    desk(BILL + " --number DAYS")
    desk("plan open --invoice DAYS --parts 2 --first-due 2026-02-01 --actor desk")
    cheque = "cheque add --customer ACME --reference CH --due-on 2026-03-01 --amount 5 "
    desk(cheque + "--received-on 2026-01-30 --actor desk")
    for cmd in [
        "move record --container CSQU3054383 --booking BKG-1 --kind empty_return "
        "--location EGALY --on 2026-02-01 --actor desk",
        "invoice interest --as-of 2026-04-01 --rate 10 --actor desk",
        "plan settle --instalment 1 --on 2026-02-01 --actor desk",
        "cheque bounce --id 1 --on 2026-02-01 --reason return --actor bank",
        cheque.replace("CH", "NEW") + "--received-on 2026-02-01 --actor desk",
    ]:
        assert "future" in desk(cmd, fail=True)
    assert desk("invoice interest --as-of 2026-04-01 --rate 10 --actor desk --preview")["preview"]
    assert desk("report cheques --as-of 2026-01-31")["held"] == "5.00"


def test_early_receipt_stays_on_account_until_issue(desk, db, world):
    ship(db, world)
    desk(DEM)
    desk(BILL + " --number BEFORE")
    desk(PAY + "2026-01-22 --amount 15 --invoice BEFORE --reference BANK")
    for day, due, held in [("23", "0.00", "15.00"), ("24", "15.00", "0.00")]:
        statement = desk("statement --customer ACME --as-of 2026-01-" + day)
        assert (statement["outstanding"], statement["credit"]) == (due, held)
        assert desk("report roll-forward --months 1 --as-of 2026-01-" + day)["ties"]


def test_statement_export_records_credit_without_new_bill(desk, db, world, tmp_path):
    ship(db, world)
    desk(DEM)
    desk(BILL + " --number PRIOR")
    desk("invoice credit --number PRIOR --issued 2026-03-02 --amount 7 --reason fee --actor desk")
    target = tmp_path / "activity.csv"
    window = " --from 2026-03-01 --to 2026-03-31 --as-of 2026-03-31"
    assert desk(f"export statement --customer ACME{window} --file '{target}'")["rows"] == 1
    row = target.read_text(encoding="utf8").splitlines()[1]
    assert "PRIOR" in row
    assert "credit_note,2026-03-02,-7.00" in row
    assert desk("report statements" + window)["count"] == 1


def test_dispute_waiver_belongs_to_decision_day(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-01-31")
    ship(db, world)
    desk(DEM)
    desk("dispute open --period 1 --opened 2026-01-26 --reason days --actor control")
    jan = desk("report monthly --month 2026-01")
    assert jan["disputes"] == {"count": 1, "waived": "0.00"}
    on(monkeypatch, "2026-03-03")
    desk("dispute decide --id 1 --decision upheld --decided 2026-03-03 --waiver 10 --actor review")
    assert desk("report monthly --month 2026-01") == jan
    assert desk("report monthly --month 2026-03")["disputes"] == {"count": 0, "waived": "10.00"}


def test_run_leaves_a_later_return_for_the_next_bill(desk, db, world):
    ship(db, world)
    desk(DEM)
    desk(DET)
    for day, total in [("15", 3000), ("31", 11500)]:
        run = desk("invoice run --issued 2026-01-" + day + " --actor billing")
        assert run["total_cents"] == total


def test_later_full_dispute_award_leaves_january_unbilled(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-01-31")
    ship(db, world)
    desk(DEM)
    clock = "clock list --from 2026-01-01 --to 2026-01-31"
    unbilled = "report unbilled-age --as-of 2026-01-31"
    before = desk(clock), desk(unbilled)
    assert before[1]["count"] == 1
    on(monkeypatch, "2026-03-02")
    desk("dispute open --period 1 --opened 2026-03-01 --reason days --actor control")
    desk("dispute decide --id 1 --decision upheld --decided 2026-03-02 --waiver 30 --actor review")
    assert desk("report unbilled-age --as-of 2026-03-02")["count"] == 0
    assert (desk(clock), desk(unbilled)) == before


def test_return_keeps_original_cheque_note_in_sent_statement(desk, monkeypatch):
    on(monkeypatch, "2026-01-31")
    desk(
        "cheque add --customer ACME --reference PAPER --amount 30 --note signed "
        "--received-on 2026-01-30 --due-on 2026-03-01 --actor till"
    )
    jan = "statement --customer ACME --as-of 2026-01-31"
    before = desk(jan)
    assert before["cheques"][0]["note"] == "signed"
    on(monkeypatch, "2026-03-02")
    desk("cheque bounce --id 1 --on 2026-03-02 --actor bank --reason funds")
    assert desk(jan) == before


def test_interest_replacement_is_only_billed_once(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-03-25")
    ship(db, world)
    desk(DEM)
    desk(BILL + " --number BASE")
    interest = "invoice interest --as-of 2026-03-25 --rate 18 --actor desk --customer ACME"
    first = desk(interest)["invoices"][0]
    assert first["total"] == "0.44"
    on(monkeypatch, "2026-04-05")
    desk(f"invoice void --number {first['number']} --actor desk --reason correction")
    assert desk(interest)["invoices"][0]["total"] == "0.44"
    assert "already carries interest" in desk(interest, fail=True)
    for month, total in [("03", "0.44"), ("04", "0.00")]:
        report = desk(f"report revenue --from 2026-{month}-01 --to 2026-{month}-30")
        assert report["months"][0]["total"] == total


def test_same_day_keeps_original_thousand_with_tax(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-01-31")
    # 909.09 + 90.91 output tax.
    desk(JANUARY.replace("13000", "90909"))
    desk("customer update --code ACME --vat-rate 10 --actor terms")
    ship(db, world, gate_out="2026-01-11")
    desk(DEM)
    assert desk(BILL)["total"] == "1000.00"
    on(monkeypatch, "2026-03-01")
    desk("customer update --code ACME --vat-rate 20 --actor terms")
    assert desk(GATE + "2026-01-11")["clocks"][0]["difference"] == "0.00"
    assert desk(VAT)["total_vat"] == "90.91"
    assert desk(REV)["months"][0]["total"] == "1000.00"


def test_unbilled_reports_deduct_both_waivers(desk, db, world, monkeypatch):
    on(monkeypatch, "2026-01-31")
    ship(db, world)
    desk(DEM)
    desk("clock waive --id 1 --on 2026-01-21 --amount 5 --reason service --actor desk")
    desk("dispute open --period 1 --opened 2026-01-21 --reason late --actor claims")
    desk("dispute decide --id 1 --decision upheld --decided 2026-01-22 --waiver 10 --actor review")
    preview = desk("invoice preview --customer ACME --issued 2026-01-31")
    assert preview["total"] == "15.00"
    report = desk("report unbilled --customer ACME --by-kind")
    assert report["customers"][0]["waived"] == "15.00"
    assert report["customers"][0]["unbilled"] == "15.00"
    assert report["by_kind"][0]["unbilled"] == "15.00"
    assert desk("report unbilled-age --as-of 2026-01-31")["amount"] == "15.00"
