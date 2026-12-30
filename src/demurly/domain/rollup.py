"""One way to add a row to a bucket, so every roll-up counts the same way.

Every grouped report in the desk builds the same shape: a dictionary keyed by the
thing being grouped, a bucket holding a count, a few sums and sometimes a set of
the containers behind it. Written out each time, the same four lines appear in a
dozen modules and a change to one of them never reaches the rest.
"""

from __future__ import annotations

from typing import Any


def tally(
    buckets: dict[str, dict[str, Any]],
    key: str,
    **increments: int,
) -> dict[str, Any]:
    """Add the given increments to the bucket for a key, creating it when new."""
    bucket = buckets.setdefault(key, {})
    for name, value in increments.items():
        bucket[name] = int(bucket.get(name, 0)) + int(value)
    return bucket


def note(buckets: dict[str, dict[str, Any]], key: str, value: Any) -> dict[str, Any]:
    """Add one member to the set a bucket keeps, so distinct things are counted once."""
    bucket = buckets.setdefault(key, {})
    members = bucket.setdefault("_members", set())
    members.add(value)
    return bucket


def members(bucket: dict[str, Any]) -> int:
    """How many distinct members a bucket saw."""
    return len(bucket.get("_members", ()))


__all__ = ["members", "note", "tally"]
