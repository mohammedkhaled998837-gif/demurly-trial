"""The desk's promise-taking is only as good as the spread."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.promise_kept_days import promise_kept_days
from demurly.domain.promises import break_promise, keep_promise, promise_payment
from demurly.store.db import Database
from money_helpers import bill

_NUMBERS: dict[str, str] = {}


def _billed(db: Database, world: World) -> str:
    if str(db.path) not in _NUMBERS:
        ship(db, world)
        _NUMBERS[str(db.path)] = str(bill(db, world)["number"])
    return _NUMBERS[str(db.path)]


def _promise(db: Database, world: World, *, amount: str = "5.00") -> int:
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=_billed(db, world),
        promised_on="2026-02-05",
        amount=amount,
    )
    return int(promise["id"])


def test_a_promise_kept_on_the_day_sits_in_the_middle_band(db: Database, world: World) -> None:
    kept = _promise(db, world)
    keep_promise(db, actor="cashier", promise_id=kept, kept_on="2026-02-05")
    payload = promise_kept_days(db)
    assert payload["kept"] == 1
    assert payload["average_days"] == 0.0
    bands = {row["band"]: row["promises"] for row in payload["bands"]}
    assert bands["about on the day"] == 1


def test_a_late_keep_lands_in_the_last_band_and_a_break_is_counted_apart(
    db: Database, world: World
) -> None:
    late = _promise(db, world)
    keep_promise(db, actor="cashier", promise_id=late, kept_on="2026-02-20")
    broken = _promise(db, world)
    break_promise(
        db, actor="credit-control", promise_id=broken, broken_on="2026-02-09", reason="no funds"
    )
    payload = promise_kept_days(db)
    assert payload["kept"] == 1
    assert payload["broken"] == 1
    assert payload["latest_days"] == 15
    bands = {row["band"]: row["promises"] for row in payload["bands"]}
    assert bands["later than a week"] == 1


def test_the_report_reaches_the_parser(db: Database, world: World, capsys) -> None:
    kept = _promise(db, world)
    keep_promise(db, actor="cashier", promise_id=kept, kept_on="2026-02-05")
    assert main(["--db", str(db.path), "report", "promise-kept-days"]) == 0
    assert "kept" in capsys.readouterr().out
