"""ISO 6346 container numbers and the tier arithmetic that prices days."""

from __future__ import annotations

from decimal import Decimal

import pytest

from demurly.domain.containers import check_digit, is_valid, normalise_container_number
from demurly.domain.tariffs import (
    average_daily_cents,
    describe,
    load_tiers,
    parse_tiers,
    price_days,
    serialise_tiers,
)
from demurly.specs.errors import DemurlyError, ErrorCode


def test_known_valid_numbers_pass() -> None:
    assert normalise_container_number("CSQU3054383") == "CSQU3054383"
    assert normalise_container_number("csqu3054383") == "CSQU3054383"
    assert normalise_container_number(" CSQU 305438-3 ") == "CSQU3054383"


def test_check_digit_matches_the_published_example() -> None:
    assert check_digit("CSQU305438") == 3


@pytest.mark.parametrize(
    "raw", ["CSQU3054384", "MSKU1234567", "CSQU305438", "CSQX3054383", "1SQU3054383", "CSQU30543A3"]
)
def test_invalid_numbers_are_refused(raw: str) -> None:
    with pytest.raises(DemurlyError) as caught:
        normalise_container_number(raw)
    assert caught.value.code is ErrorCode.INVALID_CONTAINER_NUMBER


def test_is_valid_never_raises() -> None:
    assert is_valid("CSQU3054383") is True
    assert is_valid("CSQU3054384") is False


def test_tiers_price_progressively() -> None:
    tiers = parse_tiers(
        [
            {"from_day": 1, "to_day": 5, "per_day_cents": 1000},
            {"from_day": 6, "to_day": 10, "per_day_cents": 2000},
            {"from_day": 11, "to_day": None, "per_day_cents": 4000},
        ]
    )
    assert price_days(tiers, 0) == 0
    assert price_days(tiers, 5) == 5000
    assert price_days(tiers, 7) == 5000 + 4000
    assert price_days(tiers, 12) == 5000 + 10000 + 8000


def test_tier_gaps_and_overlaps_are_refused() -> None:
    with pytest.raises(DemurlyError) as caught:
        parse_tiers([{"from_day": 2, "to_day": 5, "per_day_cents": 1000}])
    assert caught.value.code is ErrorCode.INVALID_VALUE
    with pytest.raises(DemurlyError) as caught:
        parse_tiers(
            [
                {"from_day": 1, "to_day": 5, "per_day_cents": 1000},
                {"from_day": 7, "to_day": None, "per_day_cents": 2000},
            ]
        )
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_open_ended_tier_must_be_last() -> None:
    with pytest.raises(DemurlyError) as caught:
        parse_tiers(
            [
                {"from_day": 1, "to_day": None, "per_day_cents": 1000},
                {"from_day": 2, "to_day": 5, "per_day_cents": 2000},
            ]
        )
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_empty_tier_table_is_refused() -> None:
    with pytest.raises(DemurlyError) as caught:
        parse_tiers([])
    assert caught.value.code is ErrorCode.MISSING_FIELD


def test_round_trip_through_json() -> None:
    tiers = parse_tiers([{"from_day": 1, "to_day": None, "per_day_cents": 1250}])
    assert load_tiers(serialise_tiers(tiers)) == tiers


def test_average_daily_rate_rounds_to_the_nearest_cent() -> None:
    tiers = parse_tiers(
        [
            {"from_day": 1, "to_day": 1, "per_day_cents": 1000},
            {"from_day": 2, "to_day": None, "per_day_cents": 2000},
        ]
    )
    assert average_daily_cents(tiers, 3) == 1667


def test_description_reads_like_a_tariff_sheet() -> None:
    tiers = parse_tiers(
        [
            {"from_day": 1, "to_day": 5, "per_day_cents": 1500},
            {"from_day": 6, "to_day": None, "per_day_cents": 3000},
        ]
    )
    assert describe(tiers) == "1-5: 15.00, 6+: 30.00"


def test_price_days_refuses_a_table_that_cannot_cover_the_days() -> None:
    tiers = parse_tiers([{"from_day": 1, "to_day": 2, "per_day_cents": 1000}])
    with pytest.raises(DemurlyError) as caught:
        price_days(tiers, 3)
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_price_days_rejects_negative_days() -> None:
    tiers = parse_tiers([{"from_day": 1, "to_day": None, "per_day_cents": 1000}])
    with pytest.raises(DemurlyError):
        price_days(tiers, -1)


def test_money_helpers_round_trip() -> None:
    from demurly.domain.money import format_cents, parse_cents

    assert parse_cents("15.00", field="rate") == 1500
    assert format_cents(1500) == "15.00"
    assert Decimal("0.01") == Decimal("0.01")
