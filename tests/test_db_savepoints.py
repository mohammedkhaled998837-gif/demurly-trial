"""The only identifier this module puts into SQL comes from a fixed list."""

from __future__ import annotations

import pytest

from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import SAVEPOINT_NAMES, Database, savepoint_name


def test_a_nested_block_gets_a_name_from_the_list(db: Database) -> None:
    with db.transaction(), db.transaction(), db.transaction():
        pass
    assert savepoint_name(1) == SAVEPOINT_NAMES[0]
    assert savepoint_name(3) == SAVEPOINT_NAMES[2]


def test_a_name_is_always_one_of_the_literals(db: Database) -> None:
    for depth in range(1, len(SAVEPOINT_NAMES) + 1):
        assert savepoint_name(depth) in SAVEPOINT_NAMES


def test_a_depth_past_the_list_is_refused() -> None:
    with pytest.raises(DemurlyError):
        savepoint_name(len(SAVEPOINT_NAMES) + 1)
    with pytest.raises(DemurlyError):
        savepoint_name(0)


def test_a_failed_nested_block_rolls_back_only_itself(db: Database) -> None:
    with db.transaction() as conn:
        conn.execute("INSERT INTO carriers (code, name, created_at) VALUES ('X', 'x', 'now')")
        try:
            with db.transaction():
                conn.execute(
                    "INSERT INTO carriers (code, name, created_at) VALUES ('Y', 'y', 'now')"
                )
                raise DemurlyError(ErrorCode.INVALID_VALUE, "deliberate", field="test")
        except DemurlyError:
            pass
    rows = [row["code"] for row in db.connection.execute("SELECT code FROM carriers")]
    assert "X" in rows
    assert "Y" not in rows
