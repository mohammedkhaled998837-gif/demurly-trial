"""The cheque drawer: recorded, cleared, bounced or handed back."""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import World, ship
from demurly.domain.cheques import (
    bounce_cheque,
    cancel_cheque,
    cheque_register,
    clear_cheque,
    register_cheque,
    replace_cheque,
)
from demurly.domain.invoices import create_invoice
from demurly.domain.payment_view import payment_view
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _invoice(db: Database, world: World, *, issued_on: str = "2026-01-24") -> dict:
    """Ship the container, price the period and issue the invoice a cheque pays."""
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on=issued_on
    ).invoice


def _cheque(db: Database, world: World, **overrides: object) -> dict:
    """Register one cheque with the fields a test does not care about filled in."""
    fields: dict = {
        "actor": "cashier",
        "customer_code": world.customer,
        "received_on": "2026-02-01",
        "due_on": "2026-03-01",
        "amount": "30.00",
        "reference": "CHQ-1001",
        "bank": "NBE",
        "note": "",
    }
    fields.update(overrides)
    return register_cheque(db, **fields)


def test_a_cheque_goes_into_the_drawer_as_held(db: Database, world: World) -> None:
    """The register knows the number, the bank and the day it can be presented."""
    cheque = _cheque(db, world)
    assert cheque["status"] == "held"
    assert cheque["reference"] == "CHQ-1001"
    assert cheque["amount"] == "30.00"
    assert cheque["days_left"] == 28


def test_a_cheque_cannot_fall_due_before_it_arrived(db: Database, world: World) -> None:
    """A post-dated cheque is dated forward; a past date is a keying mistake."""
    with pytest.raises(DemurlyError) as refused:
        _cheque(db, world, received_on="2026-03-01", due_on="2026-02-01")
    assert refused.value.code is ErrorCode.INVALID_VALUE


def test_the_same_number_twice_for_one_customer_is_refused(db: Database, world: World) -> None:
    """A register that accepts the same number twice cannot be counted."""
    _cheque(db, world)
    with pytest.raises(DemurlyError) as refused:
        _cheque(db, world, due_on="2026-04-01")
    assert refused.value.code is ErrorCode.DUPLICATE


def test_clearing_a_cheque_puts_the_money_in_the_ledger(db: Database, world: World) -> None:
    """A cheque that reads cleared while the ledger never saw the money is the bug."""
    invoice = _invoice(db, world)
    cheque = _cheque(db, world)
    cleared = clear_cheque(db, actor="cashier", cheque_id=cheque["id"], cleared_on="2026-03-02")
    assert cleared["status"] == "cleared"
    assert cleared["settled_on"] == "2026-03-02"
    view = payment_view(db, cleared["payment_id"])
    assert view["payment"]["amount"] == "30.00"
    assert view["payment"]["method"] == "cheque"
    assert view["payment"]["reference"] == "CHQ-1001"
    assert view["allocations"][0]["invoice"] == invoice["number"]


def test_a_bounced_cheque_leaves_the_drawer(db: Database, world: World) -> None:
    """The money never arrived, so nothing is recorded as received."""
    _invoice(db, world)
    cheque = _cheque(db, world)
    bounced = bounce_cheque(
        db,
        actor="cashier",
        cheque_id=cheque["id"],
        bounced_on="2026-03-02",
        reason="insufficient funds",
    )
    assert bounced["status"] == "bounced"
    assert bounced["note"] == "insufficient funds"
    assert cheque_register(db, as_of="2026-03-05")["held_count"] == 0
    assert cheque_register(db, as_of="2026-03-05")["bounced"] == "30.00"


def test_a_cheque_that_already_settled_cannot_settle_again(db: Database, world: World) -> None:
    """The second answer would overwrite the first one."""
    _invoice(db, world)
    cheque = _cheque(db, world)
    clear_cheque(db, actor="cashier", cheque_id=cheque["id"], cleared_on="2026-03-02")
    with pytest.raises(DemurlyError) as refused:
        bounce_cheque(
            db,
            actor="cashier",
            cheque_id=cheque["id"],
            bounced_on="2026-03-03",
            reason="late return",
        )
    assert refused.value.code is ErrorCode.TRANSITION_BLOCKED


def test_a_cancelled_cheque_is_kept_with_its_reason(db: Database, world: World) -> None:
    """A cheque handed back still explains why it is not in the drawer."""
    cheque = _cheque(db, world)
    cancelled = cancel_cheque(
        db,
        actor="cashier",
        cheque_id=cheque["id"],
        cancelled_on="2026-02-10",
        reason="customer replaced it with a transfer",
    )
    assert cancelled["status"] == "cancelled"
    register = cheque_register(db, as_of="2026-02-11", status="cancelled")
    assert register["count"] == 1
    assert register["held_cents"] == 0


def test_the_register_says_what_is_due_this_week(db: Database, world: World) -> None:
    """A cheque nobody presents on its day becomes a phone call."""
    _cheque(db, world, reference="CHQ-1001", due_on="2026-03-01")
    _cheque(db, world, reference="CHQ-1002", due_on="2026-04-15", amount="40.00")
    payload = cheque_register(db, as_of="2026-02-25", due_within=7)
    assert payload["count"] == 1
    assert payload["due_soon"] == "30.00"
    # The totals follow the filter: a drawer narrowed to the week totals the week.
    assert payload["held_cents"] == 3000
    assert cheque_register(db, as_of="2026-02-25")["held_cents"] == 7000
    assert payload["overdue_count"] == 0


def test_a_held_cheque_past_its_day_counts_as_overdue(db: Database, world: World) -> None:
    """The register counts lateness against the day it is read."""
    _cheque(db, world)
    payload = cheque_register(db, as_of="2026-03-10")
    assert payload["overdue"] == "30.00"
    assert payload["overdue_count"] == 1
    assert payload["cheques"][0]["days_left"] == -9


def test_an_unknown_status_is_refused(db: Database, world: World) -> None:
    """The register answers for the four states a cheque can be in, and no others."""
    with pytest.raises(DemurlyError) as refused:
        cheque_register(db, as_of="2026-03-10", status="lost")
    assert refused.value.code is ErrorCode.INVALID_VALUE


def _run(db: Database, *arguments: str) -> int:
    from demurly.cli.main import main

    return main(["--db", str(db.path), *arguments])


def test_the_drawer_commands_reach_the_ledger(db: Database, world: World, tmp_path: Path) -> None:
    """The parser takes the cheque family and the file it writes has one row per cheque."""
    _invoice(db, world)
    assert (
        _run(
            db,
            "cheque",
            "add",
            "--customer",
            world.customer,
            "--reference",
            "CHQ-2001",
            "--amount",
            "30.00",
            "--due-on",
            "2026-03-01",
            "--received-on",
            "2026-02-01",
            "--actor",
            "cashier",
        )
        == 0
    )
    assert _run(db, "cheque", "list", "--status", "held") == 0
    assert _run(db, "report", "cheques", "--as-of", "2026-03-05") == 0
    target = tmp_path / "cheques.csv"
    assert _run(db, "export", "cheques", "--as-of", "2026-03-05", "--file", str(target)) == 0
    lines = target.read_text(encoding="utf-8").strip().splitlines()
    assert lines[0].startswith("id,customer,reference,bank")
    assert len(lines) == 2


def test_the_drawer_rolls_up_per_bank(db: Database, world: World) -> None:
    """A desk presents cheques in one trip, so it wants them grouped by bank."""
    _cheque(db, world, reference="CHQ-3001", bank="NBE", amount="30.00", due_on="2026-03-01")
    _cheque(db, world, reference="CHQ-3002", bank="CIB", amount="20.00", due_on="2026-02-20")
    _cheque(db, world, reference="CHQ-3003", bank="NBE", amount="10.00", due_on="2026-02-25")
    payload = cheque_register(db, as_of="2026-02-01")
    assert [row["bank"] for row in payload["by_bank"]] == ["NBE", "CIB"]
    assert payload["by_bank"][0]["amount"] == "40.00"
    assert payload["by_bank"][0]["cheques"] == 2
    assert payload["by_bank"][0]["earliest_due"] == "2026-02-25"


def test_a_cleared_cheque_leaves_the_bank_rollup(db: Database, world: World) -> None:
    """The rollup is what is still in the drawer, not what passed through it."""
    _invoice(db, world)
    cheque = _cheque(db, world, bank="NBE")
    clear_cheque(db, actor="cashier", cheque_id=cheque["id"], cleared_on="2026-03-02")
    assert cheque_register(db, as_of="2026-03-05")["by_bank"] == []


def test_a_bounced_cheque_can_be_replaced(db: Database, world: World) -> None:
    """The old cheque stays in the register pointing at the paper that took its place."""
    _invoice(db, world)
    old = _cheque(db, world, reference="CHQ-4001", amount="30.00")
    bounce_cheque(
        db,
        actor="cashier",
        cheque_id=old["id"],
        bounced_on="2026-03-02",
        reason="insufficient funds",
    )
    replacement = replace_cheque(
        db,
        actor="cashier",
        cheque_id=old["id"],
        received_on="2026-03-03",
        due_on="2026-04-03",
        reference="CHQ-4002",
    )
    assert replacement["status"] == "held"
    assert replacement["amount"] == "30.00"
    register = cheque_register(db, as_of="2026-03-05", status="bounced")
    assert register["cheques"][0]["replaced_by"] == replacement["id"]


def test_a_held_cheque_replaced_by_hand_leaves_the_drawer(db: Database, world: World) -> None:
    """A cheque swapped before its date is cancelled, and the new one is what is held."""
    old = _cheque(db, world, reference="CHQ-4101", due_on="2026-03-01")
    replacement = replace_cheque(
        db,
        actor="cashier",
        cheque_id=old["id"],
        received_on="2026-02-05",
        due_on="2026-04-01",
        reference="CHQ-4102",
        bank="CIB",
    )
    held = cheque_register(db, as_of="2026-02-10")
    assert held["held_count"] == 1
    assert [row["id"] for row in held["cheques"] if row["held"]] == [replacement["id"]]
    cancelled = cheque_register(db, as_of="2026-02-10", status="cancelled")["cheques"][0]
    assert cancelled["note"] == "replaced by CHQ-4102"


def test_a_cleared_cheque_cannot_be_replaced(db: Database, world: World) -> None:
    """The money arrived; there is no paper to swap."""
    _invoice(db, world)
    cheque = _cheque(db, world, reference="CHQ-4201")
    clear_cheque(db, actor="cashier", cheque_id=cheque["id"], cleared_on="2026-03-02")
    with pytest.raises(DemurlyError) as refused:
        replace_cheque(
            db,
            actor="cashier",
            cheque_id=cheque["id"],
            received_on="2026-03-03",
            due_on="2026-04-03",
            reference="CHQ-4202",
        )
    assert refused.value.code is ErrorCode.TRANSITION_BLOCKED


def test_the_replacement_command_is_on_the_surface(db: Database, world: World) -> None:
    """A swap made at the counter is one command, not a cancel and an add."""
    old = _cheque(db, world, reference="CHQ-4301")
    assert (
        _run(
            db,
            "cheque",
            "replace",
            "--id",
            str(old["id"]),
            "--reference",
            "CHQ-4302",
            "--due-on",
            "2026-04-01",
            "--received-on",
            "2026-03-03",
            "--actor",
            "cashier",
        )
        == 0
    )


def test_the_drawer_is_counted_in_maturity_bands(db: Database, world: World) -> None:
    """A bank run is planned by the week, so the drawer is counted in bands."""
    _cheque(db, world, reference="CHQ-5001", due_on="2026-02-20", amount="10.00")
    _cheque(db, world, reference="CHQ-5002", due_on="2026-02-28", amount="20.00")
    _cheque(db, world, reference="CHQ-5003", due_on="2026-03-20", amount="40.00")
    _cheque(db, world, reference="CHQ-5004", due_on="2026-04-30", amount="30.00")
    payload = cheque_register(db, as_of="2026-02-25")
    bands = {row["band"]: row for row in payload["maturity"]}
    assert bands["overdue"]["amount"] == "10.00"
    assert bands["0-7"]["amount"] == "20.00"
    assert bands["8-30"]["amount"] == "40.00"
    assert bands["60+"]["amount"] == "30.00"
    assert sum(int(row["amount_cents"]) for row in payload["maturity"]) == payload["held_cents"]


def test_the_maturity_flag_reaches_the_command_surface(db: Database, world: World) -> None:
    """The report takes the band view."""
    from demurly.cli.main import main

    _cheque(db, world, reference="CHQ-5101")
    assert (
        main(["--db", str(db.path), "report", "cheques", "--as-of", "2026-02-10", "--maturity"])
        == 0
    )


def test_a_cheque_can_clear_short(db: Database, world: World) -> None:
    """The bank takes its commission; the register keeps the difference."""
    invoice = _invoice(db, world)
    cheque = _cheque(db, world, reference="CHQ-8001", amount="30.00")
    cleared = clear_cheque(
        db,
        actor="cashier",
        cheque_id=cheque["id"],
        cleared_on="2026-03-02",
        amount="28.50",
    )
    assert cleared["status"] == "cleared"
    assert cleared["note"] == "cleared short by 1.50"
    view = payment_view(db, cleared["payment_id"])
    assert view["payment"]["amount"] == "28.50"
    assert view["allocations"][0]["invoice"] == invoice["number"]


def test_a_cheque_cannot_clear_for_more_than_its_face_value(db: Database, world: World) -> None:
    """More than the paper says is a keying mistake, not a windfall."""
    _invoice(db, world)
    cheque = _cheque(db, world, reference="CHQ-8101", amount="30.00")
    with pytest.raises(DemurlyError) as refused:
        clear_cheque(
            db, actor="cashier", cheque_id=cheque["id"], cleared_on="2026-03-02", amount="31.00"
        )
    assert refused.value.code is ErrorCode.INVALID_VALUE


def test_the_short_clear_reaches_the_command_surface(db: Database, world: World) -> None:
    """A counter clerk records what arrived, not what the paper said."""
    _invoice(db, world)
    cheque = _cheque(db, world, reference="CHQ-8201", amount="30.00")
    assert (
        _run(
            db,
            "cheque",
            "clear",
            "--id",
            str(cheque["id"]),
            "--on",
            "2026-03-02",
            "--amount",
            "29.00",
            "--actor",
            "cashier",
        )
        == 0
    )


def test_the_drawer_rolls_up_per_account(db: Database, world: World) -> None:
    """A credit decision is about the account, not about one piece of paper."""
    _cheque(db, world, reference="CHQ-6001", due_on="2026-03-01", amount="30.00")
    _cheque(db, world, reference="CHQ-6002", due_on="2026-02-20", amount="20.00")
    payload = cheque_register(db, as_of="2026-02-10")
    row = payload["by_customer"][0]
    assert row["customer"] == world.customer
    assert row["cheques"] == 2
    assert row["amount"] == "50.00"
    assert row["earliest_due"] == "2026-02-20"


def test_the_account_rollup_reaches_the_parser(db: Database, world: World) -> None:
    """The report takes the account view."""
    from demurly.cli.main import main

    _cheque(db, world, reference="CHQ-6101")
    assert (
        main(["--db", str(db.path), "report", "cheques", "--as-of", "2026-02-10", "--by-customer"])
        == 0
    )


def test_a_returned_cheque_can_be_presented_again(db: Database, world: World) -> None:
    """The customer covered the account; the drawer keeps the return it recorded."""
    from demurly.domain.cheques import redeposit_cheque

    cheque = _cheque(db, world, reference="CHQ-7001", due_on="2026-03-01")
    bounce_cheque(
        db,
        actor="cashier",
        cheque_id=int(cheque["id"]),
        bounced_on="2026-03-05",
        reason="insufficient funds",
    )
    again = redeposit_cheque(
        db,
        actor="cashier",
        cheque_id=int(cheque["id"]),
        due_on="2026-03-20",
        reason="customer covered the account",
        redeposited_on="2026-03-10",
    )
    assert again["status"] == "held"
    assert again["due_on"] == "2026-03-20"
    assert "insufficient funds" in str(again["note"])
    assert "customer covered the account" in str(again["note"])


def test_only_a_returned_cheque_goes_back_in(db: Database, world: World) -> None:
    from demurly.domain.cheques import redeposit_cheque

    cheque = _cheque(db, world, reference="CHQ-7002")
    with pytest.raises(DemurlyError) as refusal:
        redeposit_cheque(db, actor="cashier", cheque_id=int(cheque["id"]), due_on="2026-03-20")
    assert refusal.value.code == ErrorCode.TRANSITION_BLOCKED


def test_a_cheque_cannot_be_presented_before_it_came_back(db: Database, world: World) -> None:
    from demurly.domain.cheques import redeposit_cheque

    cheque = _cheque(db, world, reference="CHQ-7003", due_on="2026-03-01")
    bounce_cheque(
        db,
        actor="cashier",
        cheque_id=int(cheque["id"]),
        bounced_on="2026-03-05",
        reason="insufficient funds",
    )
    with pytest.raises(DemurlyError) as refusal:
        redeposit_cheque(db, actor="cashier", cheque_id=int(cheque["id"]), due_on="2026-03-02")
    assert refusal.value.code == ErrorCode.INVALID_VALUE


def test_the_redeposit_reaches_the_parser(db: Database, world: World) -> None:
    from demurly.cli.main import main

    cheque = _cheque(db, world, reference="CHQ-7004", due_on="2026-03-01")
    bounce_cheque(
        db,
        actor="cashier",
        cheque_id=int(cheque["id"]),
        bounced_on="2026-03-05",
        reason="insufficient funds",
    )
    assert (
        main(
            [
                "--db",
                str(db.path),
                "cheque",
                "redeposit",
                "--id",
                str(cheque["id"]),
                "--due-on",
                "2026-03-20",
                "--actor",
                "cashier",
            ]
        )
        == 0
    )


def test_the_drawer_is_read_by_the_month_it_falls_due(db: Database, world: World) -> None:
    """A drawer that is all due in one month is a month with no paper in it."""
    _invoice(db, world)
    _cheque(db, world)
    payload = cheque_register(db, as_of="2026-02-10")
    month = payload["by_month"][0]
    assert month["month"] == "2026-03"
    assert month["cheques"] == 1
    assert month["amount_cents"] == payload["held_cents"]
