"""Decimal, money, date and render helpers: the arithmetic everything else stands on."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from demurly.cli.render import emit, money_row, table
from demurly.domain.dates import add_days, days_between, format_date, month_key, parse_date
from demurly.domain.money import (
    apply_basis_points,
    format_cents,
    parse_cents,
    parse_signed_cents,
    require_whole_cents,
)
from demurly.domain.numeric import (
    format_decimal,
    parse_decimal,
    require_non_negative,
    require_positive,
    round_half_up,
)
from demurly.specs.errors import DemurlyError, ErrorCode


def test_decimals_parse_and_format_plainly() -> None:
    assert parse_decimal(" 12.50 ", field="x") == Decimal("12.50")
    assert parse_decimal("1.5e2", field="x") == Decimal("150")
    assert format_decimal(Decimal("100.000")) == "100"
    assert format_decimal(Decimal("-0.5000")) == "-0.5"
    assert format_decimal(Decimal("-0")) == "0"


@pytest.mark.parametrize("raw", ["", "   "])
def test_blank_decimals_are_missing_fields(raw: str) -> None:
    with pytest.raises(DemurlyError) as caught:
        parse_decimal(raw, field="reading")
    assert caught.value.code is ErrorCode.MISSING_FIELD


@pytest.mark.parametrize("raw", ["nan", "inf", "-Infinity", "abc", "1,5", "0.0000001", "1e16"])
def test_bad_decimals_are_refused(raw: str) -> None:
    with pytest.raises(DemurlyError) as caught:
        parse_decimal(raw, field="reading")
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_rounding_is_half_away_from_zero() -> None:
    assert round_half_up(Decimal("2.5")) == 3
    assert round_half_up(Decimal("-2.5")) == -3


def test_positive_and_non_negative_guards() -> None:
    assert require_positive(Decimal("0.1"), field="x") == Decimal("0.1")
    assert require_non_negative(Decimal("0"), field="x") == Decimal("0")
    with pytest.raises(DemurlyError):
        require_positive(Decimal("0"), field="x")
    with pytest.raises(DemurlyError):
        require_non_negative(Decimal("-0.1"), field="x")


def test_money_parses_to_cents() -> None:
    assert parse_cents("12", field="x") == 1200
    assert parse_cents("12.3", field="x") == 1230
    assert parse_signed_cents("-2.50", field="x") == -250
    assert format_cents(-250) == "-2.50"
    assert format_cents(5) == "0.05"


def test_money_refuses_fractions_and_negatives() -> None:
    with pytest.raises(DemurlyError) as caught:
        parse_cents("1.005", field="x")
    assert caught.value.code is ErrorCode.FRACTIONAL_CENTS
    with pytest.raises(DemurlyError) as caught:
        parse_cents("-1.00", field="x")
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_basis_points_and_whole_cents() -> None:
    assert apply_basis_points(10_000, 250) == 250
    assert apply_basis_points(101, 500) == 5
    assert require_whole_cents(Decimal("1.25"), field="x") == 125
    with pytest.raises(DemurlyError) as caught:
        apply_basis_points(100, -1)
    assert caught.value.code is ErrorCode.INVALID_VALUE
    with pytest.raises(DemurlyError) as caught:
        require_whole_cents(Decimal("1.255"), field="x")
    assert caught.value.code is ErrorCode.FRACTIONAL_CENTS


def test_dates_parse_and_shift() -> None:
    assert parse_date("2026-02-28", field="d") == date(2026, 2, 28)
    assert format_date(date(2026, 12, 31)) == "2026-12-31"
    assert add_days(date(2026, 12, 31), 1) == date(2027, 1, 1)
    assert days_between(date(2026, 1, 1), date(2026, 3, 2)) == 60
    assert month_key(date(2026, 1, 5)) == "2026-01"


@pytest.mark.parametrize("raw", ["2026-2-1", "01/02/2026", "2026-02-30", "2026-02-01T00:00:00", ""])
def test_bad_dates_are_refused(raw: str) -> None:
    with pytest.raises(DemurlyError) as caught:
        parse_date(raw, field="d")
    assert caught.value.code is ErrorCode.INVALID_DATE


def test_table_renders_header_and_blank_cells() -> None:
    rendered = table(
        [{"code": "A", "flag": True, "note": None}, {"code": "B", "flag": False, "note": "x"}],
        ["code", "flag", "note"],
    )
    assert rendered.splitlines() == ["code\tflag\tnote", "A\tyes\t", "B\tno\tx"]


def test_emit_writes_json_or_text(capsys: pytest.CaptureFixture[str]) -> None:
    emit({"a": 1}, as_json=True)
    assert '"a": 1' in capsys.readouterr().out
    emit({"a": 1}, as_json=False, text="a\t1")
    assert capsys.readouterr().out.strip() == "a\t1"


def test_flatten_handles_nested_payloads(capsys: pytest.CaptureFixture[str]) -> None:
    emit({"outer": {"inner": 2}, "rows": [1, 2, 3]}, as_json=False)
    out = capsys.readouterr().out
    assert "outer.inner:\t2" in out
    assert "rows:\t3 row(s)" in out


def test_money_row_renders_cent_fields() -> None:
    rendered = money_row({"amount_cents": 3000, "name": "x"}, "amount_cents")
    assert rendered["amount_cents"] == "30.00"
    assert rendered["name"] == "x"
