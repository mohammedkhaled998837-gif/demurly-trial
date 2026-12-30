"""The cheques that came back: one bad week or a decision about how they pay."""

from __future__ import annotations

import pytest

from conftest import World
from demurly.domain.cheque_bounces import cheque_bounces
from demurly.domain.cheques import bounce_cheque, register_cheque
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _bounced(db: Database, world: World, *, reference: str, reason: str, bounced_on: str) -> dict:
    """Register a cheque and bounce it, which is the only way one gets here."""
    cheque = register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        due_on="2026-02-20",
        amount="25.00",
        reference=reference,
        bank="NBE",
    )
    return bounce_cheque(
        db,
        actor="cashier",
        cheque_id=cheque["id"],
        bounced_on=bounced_on,
        reason=reason,
    )


def test_a_returned_cheque_is_counted_with_its_reason(db: Database, world: World) -> None:
    """The reason the bank gave is the only record of why the money did not come."""
    _bounced(db, world, reference="CHQ-B1", reason="insufficient funds", bounced_on="2026-03-02")
    payload = cheque_bounces(db)
    assert payload["count"] == 1
    assert payload["bounces"][0]["reason"] == "insufficient funds"
    assert payload["amount"] == "25.00"


def test_the_bounces_are_counted_per_customer_and_per_month(db: Database, world: World) -> None:
    """Two returns in a quarter is a decision about how that account pays."""
    _bounced(db, world, reference="CHQ-B1", reason="insufficient funds", bounced_on="2026-03-02")
    _bounced(db, world, reference="CHQ-B2", reason="signature differs", bounced_on="2026-04-11")
    payload = cheque_bounces(db)
    assert payload["by_customer"][0]["bounces"] == 2
    assert payload["by_customer"][0]["last_bounced_on"] == "2026-04-11"
    assert [row["month"] for row in payload["by_month"]] == ["2026-04", "2026-03"]


def test_a_window_and_a_repeat_floor_narrow_the_report(db: Database, world: World) -> None:
    """A controller who wants repeat offenders asks for two or more."""
    _bounced(db, world, reference="CHQ-B1", reason="insufficient funds", bounced_on="2026-03-02")
    assert cheque_bounces(db, since="2026-04-01")["count"] == 0
    assert cheque_bounces(db, since="2026-03-01")["count"] == 1
    assert cheque_bounces(db, min_count=2)["by_customer"] == []


def test_a_silly_floor_is_refused(db: Database, world: World) -> None:
    """Zero is not a floor, it is a mistake."""
    with pytest.raises(DemurlyError) as refused:
        cheque_bounces(db, min_count=0)
    assert refused.value.code is ErrorCode.INVALID_VALUE


def test_a_cleared_cheque_is_not_a_bounce(db: Database, world: World) -> None:
    """Only the paper that came back belongs in this report."""
    from conftest import ship
    from demurly.domain.cheques import clear_cheque
    from demurly.domain.invoices import create_invoice
    from demurly.domain.period_admin import compute_period
    from demurly.specs.enums import ChargeKind

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    cheque = register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        due_on="2026-02-20",
        amount="25.00",
        reference="CHQ-C1",
    )
    clear_cheque(db, actor="cashier", cheque_id=cheque["id"], cleared_on="2026-02-20")
    assert cheque_bounces(db)["count"] == 0


def test_the_report_is_on_the_command_surface(db: Database, world: World) -> None:
    """The parser takes it, with both narrowings."""
    from demurly.cli.main import main

    _bounced(db, world, reference="CHQ-B9", reason="insufficient funds", bounced_on="2026-03-02")
    assert (
        main(
            [
                "--db",
                str(db.path),
                "report",
                "cheque-bounces",
                "--since",
                "2026-03-01",
                "--min-count",
                "1",
            ]
        )
        == 0
    )


def test_the_bounces_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """Whoever decides how an account pays reads the file, not the screen."""
    from demurly.domain.csv_export_registers import export_cheque_bounces

    _bounced(db, world, reference="CHQ-B1", reason="insufficient funds", bounced_on="2026-03-02")
    target = tmp_path / "bounces.csv"
    result = export_cheque_bounces(db, path=target, since="2026-03-01")
    assert result["rows"] == 1
    assert result["amount"] == "25.00"
    lines = target.read_text(encoding="utf-8").strip().splitlines()
    assert lines[0].startswith("cheque,customer,reference,bank,amount")
    assert len(lines) == 2


def test_the_bounce_export_is_on_the_surface(db: Database, world: World, tmp_path) -> None:
    """export cheque-bounces is a command of its own."""
    from demurly.cli.main import main

    _bounced(db, world, reference="CHQ-B2", reason="signature differs", bounced_on="2026-03-02")
    target = tmp_path / "bounces.csv"
    assert main(["--db", str(db.path), "export", "cheque-bounces", "--file", str(target)]) == 0


def test_the_returns_group_by_what_the_bank_said(db: Database, world: World) -> None:
    """A returned cheque is a credit signal, and the bank's words are the evidence."""
    from demurly.domain.cheque_bounces import cheque_bounces

    _bounced(db, world, reference="CHQ-R1", reason="insufficient funds", bounced_on="2026-03-02")
    _bounced(
        db,
        world,
        reference="CHQ-R2",
        reason="returned: insufficient funds - told customer",
        bounced_on="2026-03-03",
    )
    _bounced(db, world, reference="CHQ-R3", reason="signature differs", bounced_on="2026-03-04")
    payload = cheque_bounces(db)
    reasons = {row["reason"]: row for row in payload["by_reason"]}
    assert set(reasons) == {"insufficient funds", "signature differs"}
    assert reasons["insufficient funds"]["bounces"] == 2
    assert reasons["insufficient funds"]["customers"] == 1


def test_the_reason_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    from demurly.cli.main import main

    _bounced(db, world, reference="CHQ-R4", reason="account closed", bounced_on="2026-03-02")
    assert main(["--db", str(db.path), "report", "cheque-bounces", "--by-reason"]) == 0
    assert "account closed" in capsys.readouterr().out


def test_a_hyphen_inside_the_reason_does_not_cut_it(db: Database, world: World) -> None:
    """A note reading "post-dated cheque - told customer" is about post-dated paper."""
    from demurly.domain.cheque_bounces import cheque_bounces

    _bounced(
        db,
        world,
        reference="CHQ-R5",
        reason="post-dated cheque - told customer",
        bounced_on="2026-03-02",
    )
    payload = cheque_bounces(db)
    assert payload["by_reason"][0]["reason"] == "post-dated cheque"


def test_the_returns_group_by_the_bank_that_took_them(db: Database, world: World) -> None:
    """A bank whose paper keeps coming back is a conversation with the customer."""
    from demurly.domain.cheque_bounces import cheque_bounces

    _bounced(db, world, reference="CHQ-BK1", reason="insufficient funds", bounced_on="2026-03-02")
    _bounced(db, world, reference="CHQ-BK2", reason="signature differs", bounced_on="2026-03-03")
    payload = cheque_bounces(db)
    assert payload["by_bank"][0]["bounces"] == 2
    assert payload["by_bank"][0]["customers"] == 1


def test_the_bank_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    from demurly.cli.main import main

    _bounced(db, world, reference="CHQ-BK3", reason="account closed", bounced_on="2026-03-02")
    assert main(["--db", str(db.path), "report", "cheque-bounces", "--by-bank"]) == 0
    assert "bounces" in capsys.readouterr().out
