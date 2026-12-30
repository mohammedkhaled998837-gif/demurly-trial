"""A path the user types is resolved before anything is written beside it."""

from __future__ import annotations

from pathlib import Path

import pytest

from demurly.domain.importexport import export_backup, restore_backup
from demurly.specs.errors import DemurlyError
from demurly.store.db import Database


def test_export_resolves_a_relative_path(db: Database, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    payload = export_backup(db, path=Path("backup.zip"))
    assert Path(payload["path"]).is_absolute()
    assert Path(payload["path"]).exists()
    assert Path(payload["path"]).parent == tmp_path.resolve()


def test_restore_resolves_both_paths(db: Database, tmp_path: Path) -> None:
    backup = tmp_path / "backup.zip"
    export_backup(db, path=backup)
    target = tmp_path / "restored.db"
    restore_backup(backup_path=backup, target_path=target)
    assert target.exists()


def test_restore_refuses_a_missing_backup(db: Database, tmp_path: Path) -> None:
    with pytest.raises(DemurlyError):
        restore_backup(backup_path=tmp_path / "nothing.zip", target_path=tmp_path / "out.db")
