"""The desk starts on the same UTC day in every test."""

from datetime import datetime, timedelta, timezone
from time import monotonic

import pytest

from demurly.store import db

OPENING = datetime(2027, 1, 1, 9, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def desk_day(monkeypatch: pytest.MonkeyPatch) -> None:
    start = monotonic()
    monkeypatch.setattr(db, "now", lambda: OPENING + timedelta(seconds=monotonic() - start))
