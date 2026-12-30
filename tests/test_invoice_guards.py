"""The three questions every movement of invoice money asks first.

A credit note, a write-off and an applied deposit each refuse the same three
things. One case per refusal, on the guard itself, so a caller that forgets to
ask cannot pass by having its own copy of the check drift.
"""

from __future__ import annotations

import pytest

from demurly.domain.invoice_guards import positive_cents, require_live_invoice, require_within
from demurly.specs.errors import DemurlyError, ErrorCode


def test_a_non_positive_amount_is_refused_by_name() -> None:
    with pytest.raises(DemurlyError) as refused:
        positive_cents("0.00", label="a credit note")
    assert refused.value.code is ErrorCode.INVALID_VALUE
    assert "a credit note must be positive" in str(refused.value)


def test_a_void_invoice_is_refused() -> None:
    with pytest.raises(DemurlyError) as refused:
        require_live_invoice({"number": "INV-1", "status": "void"})
    assert refused.value.code is ErrorCode.INVOICE_STATE
    assert refused.value.field == "number"


def test_an_amount_past_what_is_open_is_refused() -> None:
    with pytest.raises(DemurlyError) as refused:
        require_within(500, 600, label="credit", invoice={"number": "INV-1"})
    assert refused.value.code is ErrorCode.INVALID_VALUE
    assert "exceeds the 5.00 still open on invoice INV-1" in str(refused.value)


def test_a_live_invoice_within_its_open_amount_passes() -> None:
    require_live_invoice({"number": "INV-1", "status": "issued"})
    require_within(500, 500, label="credit", invoice={"number": "INV-1"})
