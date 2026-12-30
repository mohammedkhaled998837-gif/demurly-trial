"""One number per account, so the desk knows who to look at first."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.cheques import bounce_cheque, register_cheque
from demurly.domain.credit_holds import place_credit_hold
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.risk_score import risk_scores
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _owing(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")


def test_an_account_with_nothing_wrong_scores_low(db: Database, world: World) -> None:
    payload = risk_scores(db, as_of="2026-02-10")
    assert payload["accounts"][0]["score"] == 0.0
    assert payload["accounts"][0]["reason"] == "nothing to look at"


def test_late_money_and_old_bills_raise_the_score(db: Database, world: World) -> None:
    _owing(db, world)
    payload = risk_scores(db, as_of="2026-06-10")
    account = payload["accounts"][0]
    assert account["score"] > 0
    assert account["overdue_cents"] == 3000
    assert account["reason"] in {"money is late", "the oldest bill is old"}


def test_a_returned_cheque_counts_against_the_account(db: Database, world: World) -> None:
    cheque = register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-02",
        due_on="2026-02-01",
        amount="30.00",
        reference="CHQ-RS1",
    )
    bounce_cheque(
        db,
        actor="cashier",
        cheque_id=int(cheque["id"]),
        bounced_on="2026-02-05",
        reason="insufficient funds",
    )
    payload = risk_scores(db, as_of="2026-02-10")
    assert payload["accounts"][0]["bounces"] == 1
    assert payload["accounts"][0]["parts"]["bounces"] > 0


def test_a_stopped_account_scores_the_top(db: Database, world: World) -> None:
    """The desk has made its own judgement; the list should agree with it."""
    place_credit_hold(db, actor="credit-control", customer_code=world.customer, reason="over limit")
    payload = risk_scores(db, as_of="2026-02-10")
    assert payload["accounts"][0]["score"] == 100.0
    assert payload["accounts"][0]["reason"] == "the account is stopped"


def test_the_score_reaches_the_parser(db: Database, world: World, capsys) -> None:
    _owing(db, world)
    assert main(["--db", str(db.path), "report", "risk", "--as-of", "2026-06-10"]) == 0
    assert world.customer in capsys.readouterr().out


def test_the_scores_can_be_read_per_trade(db: Database, world: World) -> None:
    """A segment with one bad account should not outrank one where every account is bad."""
    from demurly.domain.registry import update_customer_terms

    _owing(db, world)
    update_customer_terms(db, actor="credit-control", code=world.customer, segment="traders")
    payload = risk_scores(db, as_of="2026-06-10")
    segment = payload["by_segment"][0]
    assert segment["segment"] == "TRADERS"
    assert segment["accounts"] == 1
    assert segment["average_score"] == payload["accounts"][0]["score"]


def test_the_segment_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    _owing(db, world)
    assert (
        main(["--db", str(db.path), "report", "risk", "--as-of", "2026-06-10", "--by-segment"]) == 0
    )
    assert "average_score" in capsys.readouterr().out


def test_the_list_can_be_cut_to_the_worst_few(db: Database, world: World) -> None:
    """A morning has room for a handful of calls, not for the whole book."""
    from demurly.domain.registry import register_customer

    _owing(db, world)
    register_customer(db, actor="setup", code="BETA", name="Beta Trading")
    assert (
        main(["--db", str(db.path), "report", "risk", "--as-of", "2026-06-10", "--top", "1"]) == 0
    )
    assert main(["--db", str(db.path), "report", "risk", "--top", "0"]) == 2
