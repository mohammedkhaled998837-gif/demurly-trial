"""Store helpers, audit queries and the CLI's usage-error path."""

from __future__ import annotations

import sqlite3

import pytest

from conftest import World
from demurly.cli.main import main
from demurly.cli.render import emit
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit
from demurly.store.db import Database
from demurly.store.query import execute, exists, fetch_all, fetch_one, find_one


def test_query_helpers_answer_and_refuse(db: Database) -> None:
    connection = db.connection
    assert fetch_all(connection, "SELECT 1 AS one") == [{"one": 1}]
    assert find_one(connection, "SELECT 1 AS one WHERE 0") is None
    assert exists(connection, "SELECT 1 AS one") is True
    with pytest.raises(DemurlyError) as caught:
        fetch_one(connection, "SELECT 1 AS one WHERE 0", {}, entity="thing", key=7)
    assert caught.value.code is ErrorCode.NOT_FOUND
    assert "7" in caught.value.detail


def test_execute_returns_the_new_row_id(db: Database, world: World) -> None:
    from demurly.store import organisation

    site = organisation.get_location(db.connection, world.port)
    new_id = execute(
        db.connection,
        "INSERT INTO holidays (location_id, day, name) VALUES (:location, :day, :name)",
        {"location": int(site["id"]), "day": "2026-05-01", "name": "Labour Day"},
    )
    assert new_id > 0


def test_audit_entries_are_listed_per_entity(db: Database, world: World) -> None:
    connection = db.connection
    rows = audit.recent(connection, limit=5)
    assert rows
    entity = rows[0]["entity"]
    entity_id = int(rows[0]["entity_id"])
    entries = audit.entries_for(connection, entity=entity, entity_id=entity_id, limit=5)
    assert entries
    assert entries[0]["entity"] == entity
    assert isinstance(entries[0]["detail"], dict)


def test_audit_requires_an_actor(db: Database) -> None:
    with pytest.raises(DemurlyError) as caught:
        audit.record(db.connection, actor="  ", action="x", entity="y", entity_id=1)
    assert caught.value.code is ErrorCode.ACTOR_REQUIRED
    with pytest.raises(DemurlyError) as caught:
        audit.record(db.connection, actor="a" * 200, action="x", entity="y", entity_id=1)
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_audit_record_needs_an_action_and_entity(db: Database) -> None:
    with pytest.raises(ValueError, match="action and an entity"):
        audit.record(db.connection, actor="desk", action=" ", entity="x", entity_id=1)


def test_foreign_key_violations_are_reported(db: Database) -> None:
    db.connection.execute("PRAGMA foreign_keys = OFF")
    db.connection.execute(
        "INSERT INTO containers (number, type_id, carrier_id, status, created_at) "
        "VALUES ('CSQU3054383', 99, 99, 'in_transit', 'now')"
    )
    db.connection.execute("PRAGMA foreign_keys = ON")
    assert db.foreign_key_violations()


def test_an_unknown_option_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--db", "unused.db", "container", "list", "--nonsense"])
    assert code == 2
    assert "No such option" in capsys.readouterr().err


def test_a_missing_required_option_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--db", "unused.db", "container", "add"])
    assert code == 2
    assert "Missing option" in capsys.readouterr().err


def test_flatten_summarises_lists(capsys: pytest.CaptureFixture[str]) -> None:
    emit({"rows": [{"a": 1}, {"a": 2}], "flag": False}, as_json=False)
    out = capsys.readouterr().out
    assert "rows:\t2 row(s)" in out
    assert "flag:\tno" in out


def test_close_on_a_database_twice_is_harmless(tmp_path: pytest.TempPathFactory) -> None:
    database = Database.create(tmp_path / "ledger.db")  # type: ignore[operator]
    database.close()
    database.close()


def test_integrity_problems_are_empty_for_a_fresh_ledger(db: Database) -> None:
    assert db.integrity_problems() == []
    assert db.foreign_key_violations() == []


def test_connection_is_exposed_for_repositories(db: Database) -> None:
    assert isinstance(db.connection, sqlite3.Connection)


def test_holidays_are_read_back_for_a_location(db: Database, world: World) -> None:
    from demurly.domain.calendar import holidays_for, register_holiday
    from demurly.store import organisation

    location = organisation.get_location(db.connection, world.port)
    register_holiday(
        db.connection, location_id=int(location["id"]), day="2026-03-08", name="Test holiday"
    )
    holidays = holidays_for(db.connection, int(location["id"]))
    assert any(day.isoformat() == "2026-03-08" for day in holidays)


def test_abort_is_reported_as_usage(capsys: pytest.CaptureFixture[str]) -> None:
    import click

    from demurly.cli import main as cli_main

    original = cli_main.cli.main

    def raise_abort(*args: object, **kwargs: object) -> None:
        raise click.exceptions.Abort()

    cli_main.cli.main = raise_abort  # type: ignore[method-assign]
    try:
        assert cli_main.main(["--db", "unused.db", "container", "list"]) == 2
    finally:
        cli_main.cli.main = original  # type: ignore[method-assign]
    assert "aborted" in capsys.readouterr().err
