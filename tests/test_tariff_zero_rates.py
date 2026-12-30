"""A free band and a rate keyed as zero look the same in a tier."""

from __future__ import annotations

import json

from conftest import World
from demurly.domain.tariff_zero_rates import tariff_zero_rates
from demurly.store.db import Database


def _zero_a_tier(db: Database) -> None:
    """Key the first tier of the demurrage tariff at nothing, as a mistyped rate would."""
    db.connection.execute(
        "UPDATE tariffs SET tiers_json = ? WHERE charge_kind = 'demurrage'",
        (
            json.dumps(
                [
                    {"from_day": 1, "to_day": 5, "per_day_cents": 0},
                    {"from_day": 6, "to_day": None, "per_day_cents": 3000},
                ]
            ),
        ),
    )
    db.connection.commit()


def test_the_seeded_tariffs_price_every_tier(db: Database, world: World) -> None:
    """The fixture world prices its days, so nothing shows as zero."""
    assert tariff_zero_rates(db)["count"] == 0


def test_a_tariff_with_a_zero_tier_is_named(db: Database, world: World) -> None:
    """A tier that prices a day at nothing is either a free band or a mistake."""
    _zero_a_tier(db)
    payload = tariff_zero_rates(db)
    assert payload["count"] == 1
    entry = payload["tariffs"][0]
    assert entry["carrier"] == world.carrier
    assert entry["kind"] == "demurrage"
    assert entry["zero_tiers"][0]["tier"] == 1
    assert payload["tiers"] == 1
