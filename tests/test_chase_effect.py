"""Whether chasing a promise actually brings the money in."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.chase_effect import chase_effect
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promise_chases import chase_promise
from demurly.domain.promises import break_promise, keep_promise, promise_payment
from demurly.specs.enums import ChargeKind, ChaseChannel
from demurly.store.db import Database


def _promise(db: Database, world: World, *, amount: str = "10.00") -> int:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    invoice = create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=str(invoice["number"]),
        promised_on="2026-02-10",
        amount=amount,
    )
    return int(promise["id"])


def _chase(db: Database, promise_id: int, *, on: str = "2026-02-05") -> None:
    chase_promise(
        db,
        actor="credit-control",
        promise_id=promise_id,
        chased_on=on,
        channel=ChaseChannel.CALL,
    )


def test_a_chase_before_a_kept_promise_counts_as_work_that_landed(
    db: Database, world: World
) -> None:
    promise_id = _promise(db, world)
    _chase(db, promise_id)
    keep_promise(db, actor="cashier", promise_id=promise_id, kept_on="2026-02-10")
    payload = chase_effect(db)
    assert payload["count"] == 1
    assert payload["kept"] == 1
    assert payload["kept_share"] == 100.0
    assert payload["collected"] == "10.00"


def test_a_chase_before_a_broken_promise_bought_a_day(db: Database, world: World) -> None:
    promise_id = _promise(db, world)
    _chase(db, promise_id)
    break_promise(
        db,
        actor="credit-control",
        promise_id=promise_id,
        broken_on="2026-02-20",
        reason="gone quiet",
    )
    payload = chase_effect(db)
    assert payload["broken"] == 1
    assert payload["kept_share"] == 0.0
    assert payload["collected_cents"] == 0


def test_a_promise_still_open_has_no_answer_yet(db: Database, world: World) -> None:
    promise_id = _promise(db, world)
    _chase(db, promise_id)
    payload = chase_effect(db)
    assert payload["waiting"] == 1
    assert payload["kept_share"] == 0.0


def test_the_channel_and_the_caller_are_both_answered(db: Database, world: World) -> None:
    promise_id = _promise(db, world)
    _chase(db, promise_id)
    keep_promise(db, actor="cashier", promise_id=promise_id, kept_on="2026-02-10")
    payload = chase_effect(db)
    assert payload["by_channel"][0]["channel"] == "call"
    assert payload["by_actor"][0]["by"] == "credit-control"
    assert payload["by_actor"][0]["collected"] == "10.00"


def test_the_chases_can_be_read_per_account(db: Database, world: World) -> None:
    """Some accounts answer a call and some answer nothing; the report says which."""
    promise_id = _promise(db, world)
    _chase(db, promise_id)
    keep_promise(db, actor="cashier", promise_id=promise_id, kept_on="2026-02-10")
    payload = chase_effect(db)
    account = payload["by_customer"][0]
    assert account["customer"] == world.customer
    assert account["kept"] == 1
    assert account["collected"] == "10.00"


def test_the_account_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    promise_id = _promise(db, world)
    _chase(db, promise_id)
    assert main(["--db", str(db.path), "report", "chase-effect", "--by-customer"]) == 0
    assert world.customer in capsys.readouterr().out


def test_the_chases_are_read_month_by_month(db: Database, world: World, capsys) -> None:
    """A quarter of chasing that works is worth knowing before the next quarter."""
    promise_id = _promise(db, world)
    _chase(db, promise_id)
    keep_promise(db, actor="cashier", promise_id=promise_id, kept_on="2026-02-10")
    payload = chase_effect(db)
    month = payload["by_month"][0]
    assert month["chases"] == 1
    assert month["kept"] == 1
    assert main(["--db", str(db.path), "report", "chase-effect", "--by-month"]) == 0
