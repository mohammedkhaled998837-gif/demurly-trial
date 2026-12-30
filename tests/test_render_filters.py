"""The text a report prints must say which filters it was asked for."""

from __future__ import annotations

from demurly.cli.render import filters


def test_a_narrowed_report_says_so_in_the_text() -> None:
    """A reader cannot tell a narrowed answer from the whole book without this."""
    assert filters({"customer": "ACME"}, "customer") == "\ncustomer\tACME"


def test_no_filter_prints_nothing() -> None:
    """An unfiltered report should not grow an empty line."""
    assert filters({"customer": None}, "customer") == ""


def test_every_named_filter_is_printed_in_order() -> None:
    payload = {"customer": "ACME", "window": ["2026-01-01", "2026-01-31"], "min_days": None}
    assert filters(payload, "customer", "window", "min_days") == (
        "\ncustomer\tACME\nwindow\t['2026-01-01', '2026-01-31']"
    )
