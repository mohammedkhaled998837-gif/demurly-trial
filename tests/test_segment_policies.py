"""Credit policy per segment: the terms a trade starts on."""

from __future__ import annotations

import pytest

from conftest import World
from demurly.domain.segment_policies import (
    remove_segment_policy,
    segment_policies,
    set_segment_policy,
)
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def test_a_policy_writes_the_terms_a_segment_trades_on(db: Database) -> None:
    """The numbers a desk types on every new forwarder, written down once."""
    policy = set_segment_policy(
        db,
        actor="credit-control",
        segment="nvocc",
        payment_terms_days=45,
        credit_limit_cents=50_000,
        claim_window_days=21,
    )
    assert policy["segment"] == "NVOCC"
    assert policy["payment_terms_days"] == 45
    assert policy["credit_limit"] == "500.00"
    assert policy["claim_window_days"] == 21


def test_a_policy_keeps_the_terms_it_was_not_given(db: Database) -> None:
    """Changing the limit should not silently reset the terms."""
    set_segment_policy(
        db, actor="credit-control", segment="nvocc", payment_terms_days=45, claim_window_days=21
    )
    updated = set_segment_policy(
        db, actor="credit-control", segment="NVOCC", credit_limit_cents=10_000
    )
    assert updated["payment_terms_days"] == 45
    assert updated["claim_window_days"] == 21
    assert updated["credit_limit"] == "100.00"


def test_a_policy_starts_from_the_desk_default(db: Database) -> None:
    """A segment with no policy yet starts at thirty days and no limit."""
    policy = set_segment_policy(db, actor="credit-control", segment="shipper")
    assert policy["payment_terms_days"] == 30
    assert policy["credit_limit_cents"] == 0
    assert policy["claim_window_days"] == 0


def test_terms_outside_the_range_are_refused(db: Database) -> None:
    """A policy the schema would refuse is refused here, with the field named."""
    with pytest.raises(DemurlyError) as refused:
        set_segment_policy(db, actor="desk", segment="nvocc", payment_terms_days=400)
    assert refused.value.code is ErrorCode.INVALID_VALUE
    assert "payment terms" in str(refused.value)
    with pytest.raises(DemurlyError):
        set_segment_policy(db, actor="desk", segment="nvocc", credit_limit_cents=-1)


def test_the_policies_are_listed_in_segment_order(db: Database) -> None:
    """The list is what a new joiner reads to learn the desk's terms."""
    set_segment_policy(db, actor="desk", segment="shipper", payment_terms_days=30)
    set_segment_policy(db, actor="desk", segment="nvocc", payment_terms_days=45)
    payload = segment_policies(db)
    assert [row["segment"] for row in payload["policies"]] == ["NVOCC", "SHIPPER"]
    assert payload["count"] == 2
    assert payload["default_terms_days"] == 30


def test_a_policy_can_be_removed(db: Database) -> None:
    """Removing one puts the segment back on the desk default."""
    set_segment_policy(db, actor="desk", segment="nvocc", payment_terms_days=45)
    removed = remove_segment_policy(db, actor="desk", segment="nvocc")
    assert removed["removed"] is True
    assert segment_policies(db)["count"] == 0


def test_removing_a_policy_that_is_not_there_is_refused(db: Database) -> None:
    """A removal that quietly did nothing reads as though somebody cleared it."""
    with pytest.raises(DemurlyError) as refused:
        remove_segment_policy(db, actor="desk", segment="nvocc")
    assert refused.value.code is ErrorCode.NOT_FOUND


def test_the_policy_is_audited(db: Database, world: World) -> None:
    """Who set the terms, and when, is part of the record."""
    set_segment_policy(db, actor="credit-control", segment="nvocc", payment_terms_days=45)
    rows = db.connection.execute(
        "SELECT action, detail_json FROM audit_log WHERE action = 'segment.policy'"
    ).fetchall()
    assert rows
    assert "NVOCC" in str(rows[-1]["detail_json"])


def test_a_new_customer_starts_on_its_segment_policy(db: Database) -> None:
    """A new forwarder starts on the forwarder terms, not on the last person's typing."""
    from demurly.domain.registry import register_customer

    set_segment_policy(
        db,
        actor="credit-control",
        segment="nvocc",
        payment_terms_days=45,
        credit_limit_cents=50_000,
        claim_window_days=21,
    )
    customer = register_customer(db, actor="setup", code="NVO1", name="Delta", segment="nvocc")
    assert customer["payment_terms_days"] == 45
    assert customer["credit_limit_cents"] == 50_000
    assert customer["claim_window_days"] == 21


def test_what_the_clerk_typed_wins_over_the_policy(db: Database) -> None:
    """A negotiated term is not overruled by the trade's default."""
    from demurly.domain.registry import register_customer

    set_segment_policy(db, actor="desk", segment="nvocc", payment_terms_days=45)
    customer = register_customer(
        db, actor="setup", code="NVO1", name="Delta", segment="nvocc", payment_terms_days=15
    )
    assert customer["payment_terms_days"] == 15


def test_a_customer_with_no_segment_starts_on_the_desk_default(db: Database) -> None:
    """A desk that has not grouped its customers still works."""
    from demurly.domain.registry import register_customer

    set_segment_policy(db, actor="desk", segment="nvocc", payment_terms_days=45)
    customer = register_customer(db, actor="setup", code="ACME", name="Acme Trading")
    assert customer["payment_terms_days"] == 30
    assert customer["credit_limit_cents"] == 0


def test_the_policy_commands_run_from_the_parser(db: Database, capsys) -> None:
    """The desk writes the terms and reads them back without the database."""
    from demurly.cli.main import main

    assert (
        main(
            [
                "--db",
                str(db.path),
                "credit",
                "policy",
                "--segment",
                "nvocc",
                "--terms",
                "45",
                "--credit-limit",
                "500.00",
                "--claim-window",
                "21",
                "--actor",
                "credit-control",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "terms\t45" in out
    assert "credit_limit\t500.00" in out
    assert main(["--db", str(db.path), "credit", "policies"]) == 0
    listing = capsys.readouterr().out
    assert "NVOCC" in listing
    assert "count\t1" in listing
    assert (
        main(
            [
                "--db",
                str(db.path),
                "credit",
                "policy-remove",
                "--segment",
                "nvocc",
                "--actor",
                "credit-control",
            ]
        )
        == 0
    )
    assert "removed\tTrue" in capsys.readouterr().out


def test_a_customer_on_the_policy_terms_does_not_drift(db: Database) -> None:
    """The report is the exception, not the book."""
    from demurly.domain.registry import register_customer
    from demurly.domain.terms_drift import terms_drift

    set_segment_policy(db, actor="desk", segment="nvocc", payment_terms_days=45)
    register_customer(db, actor="setup", code="NVO1", name="Delta", segment="nvocc")
    assert terms_drift(db)["customers"] == []


def test_a_negotiated_term_shows_as_drift(db: Database) -> None:
    """A deal somebody made looks the same as a typo until somebody looks."""
    from demurly.domain.registry import register_customer
    from demurly.domain.terms_drift import terms_drift

    set_segment_policy(db, actor="desk", segment="nvocc", payment_terms_days=45)
    register_customer(
        db, actor="setup", code="NVO1", name="Delta", segment="nvocc", payment_terms_days=60
    )
    rows = terms_drift(db)["customers"]
    assert rows[0]["customer"] == "NVO1"
    assert rows[0]["terms"] == 60
    assert rows[0]["policy_terms"] == 45
    assert rows[0]["terms_drift"] == 15


def test_a_limit_or_claim_window_drift_is_reported_too(db: Database) -> None:
    """Terms are not the only number a policy carries."""
    from demurly.domain.registry import register_customer
    from demurly.domain.terms_drift import terms_drift

    set_segment_policy(
        db, actor="desk", segment="nvocc", credit_limit_cents=50_000, claim_window_days=21
    )
    register_customer(
        db,
        actor="setup",
        code="NVO1",
        name="Delta",
        segment="nvocc",
        credit_limit_cents=100_000,
        claim_window_days=0,
    )
    row = terms_drift(db)["customers"][0]
    assert row["limit_drift_cents"] == 50_000
    assert row["claim_drift"] == -21


def test_a_segment_with_no_policy_is_left_out(db: Database) -> None:
    """There is nothing to drift from, and the list should not be the book."""
    from demurly.domain.registry import register_customer
    from demurly.domain.terms_drift import terms_drift

    register_customer(db, actor="setup", code="NVO1", name="Delta", segment="nvocc")
    assert terms_drift(db)["customers"] == []
    assert terms_drift(db)["count"] == 0


def test_the_drift_can_be_asked_for_one_segment(db: Database) -> None:
    """A manager reviewing one trade does not want the others in the way."""
    from demurly.domain.registry import register_customer
    from demurly.domain.terms_drift import terms_drift

    set_segment_policy(db, actor="desk", segment="nvocc", payment_terms_days=45)
    set_segment_policy(db, actor="desk", segment="shipper", payment_terms_days=30)
    register_customer(
        db, actor="setup", code="NVO1", name="Delta", segment="nvocc", payment_terms_days=60
    )
    register_customer(
        db, actor="setup", code="SHP1", name="Epsilon", segment="shipper", payment_terms_days=90
    )
    assert terms_drift(db)["count"] == 2
    one = terms_drift(db, segment="nvocc")
    assert [row["customer"] for row in one["customers"]] == ["NVO1"]
    assert one["segments"] == ["NVOCC"]


def test_the_drift_report_runs_from_the_parser(db: Database, capsys) -> None:
    """`report terms-drift` answers through the real parser."""
    from demurly.cli.main import main
    from demurly.domain.registry import register_customer

    set_segment_policy(db, actor="desk", segment="nvocc", payment_terms_days=45)
    register_customer(
        db, actor="setup", code="NVO1", name="Delta", segment="nvocc", payment_terms_days=60
    )
    capsys.readouterr()
    assert main(["--db", str(db.path), "report", "terms-drift"]) == 0
    out = capsys.readouterr().out
    assert "NVO1" in out
    assert "customers\t1" in out


def test_the_drift_can_be_written_as_csv(db: Database, tmp_path) -> None:
    """Somebody works the list one account at a time, so it leaves as a file."""
    import csv

    from demurly.domain.csv_export_credit import export_terms_drift
    from demurly.domain.registry import register_customer

    set_segment_policy(db, actor="desk", segment="nvocc", payment_terms_days=45)
    register_customer(
        db, actor="setup", code="NVO1", name="Delta", segment="nvocc", payment_terms_days=60
    )
    path = tmp_path / "drift.csv"
    result = export_terms_drift(db, path=path)
    assert result["rows"] == 1
    assert result["segments"] == ["NVOCC"]
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["customer"] == "NVO1"
    assert rows[0]["terms_drift"] == "15"


def test_the_drift_export_runs_from_the_parser(db: Database, tmp_path, capsys) -> None:
    """`export terms-drift` writes the file and says how many accounts it wrote."""
    from demurly.cli.main import main
    from demurly.domain.registry import register_customer

    set_segment_policy(db, actor="desk", segment="nvocc", payment_terms_days=45)
    register_customer(
        db, actor="setup", code="NVO1", name="Delta", segment="nvocc", payment_terms_days=60
    )
    target = tmp_path / "drift.csv"
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db.path),
                "export",
                "terms-drift",
                "--segment",
                "nvocc",
                "--file",
                str(target),
            ]
        )
        == 0
    )
    assert "rows\t1" in capsys.readouterr().out
    assert target.exists()
