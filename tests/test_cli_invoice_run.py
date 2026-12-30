"""The invoice-run and VAT-export commands, called the way a desk calls them."""

from __future__ import annotations

from pathlib import Path

from demurly.cli.main import main


def _init(db_path: Path) -> None:
    assert main(["--db", str(db_path), "init"]) == 0


def test_a_run_without_interest_still_runs(tmp_path: Path, capsys) -> None:
    db = tmp_path / "cli.db"
    _init(db)
    capsys.readouterr()
    assert main(["--db", str(db), "invoice", "run", "--issued", "2026-02-15", "--actor", "b"]) == 0
    out = capsys.readouterr().out
    assert "raised\t0" in out
    assert "interest" not in out


def test_a_run_with_the_interest_flag_refuses_a_book_with_no_rates(tmp_path: Path, capsys) -> None:
    db = tmp_path / "cli.db"
    _init(db)
    capsys.readouterr()
    code = main(
        [
            "--db",
            str(db),
            "invoice",
            "run",
            "--issued",
            "2026-02-15",
            "--interest",
            "--actor",
            "billing",
        ]
    )
    assert code == 2
    assert "no customer carries an interest rate" in capsys.readouterr().err


def test_the_vat_export_writes_the_file_named(tmp_path: Path, capsys) -> None:
    db = tmp_path / "cli.db"
    _init(db)
    target = tmp_path / "vat.csv"
    capsys.readouterr()
    code = main(
        [
            "--db",
            str(db),
            "export",
            "vat",
            "--from",
            "2026-01-01",
            "--to",
            "2026-01-31",
            "--file",
            str(target),
        ]
    )
    assert code == 0
    assert target.exists()
    assert target.read_text(encoding="utf-8").startswith("kind,number,customer,vat_number")
