"""Initialisation and diagnostics.

``diagnose`` is deliberately suspicious: it recomputes invoice arithmetic, checks
that allocations never exceed what an invoice asked for, verifies that every
charge period still has the moves that produced it, and re-reads every tariff
tier table. A ledger that passes is a ledger an operator can bill from.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from demurly.domain.tariffs import load_tiers
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.specs.schema import SCHEMA_VERSION
from demurly.store.db import Database
from demurly.store.query import fetch_all
from demurly.store.tables import COUNT_SQL


def initialise(path: Path) -> Database:
    """Create a new ledger at ``path``."""
    return Database.create(path)


def diagnose(db: Database) -> dict[str, Any]:
    """Run every structural check and return a list of results."""
    conn = db.connection
    checks: list[dict[str, Any]] = []

    def add(name: str, problems: list[str]) -> None:
        checks.append(
            {"check": name, "ok": not problems, "problems": problems[:10], "count": len(problems)}
        )

    add(
        "schema version",
        [] if db.schema_version == SCHEMA_VERSION else [f"found {db.schema_version}"],
    )
    add("sqlite integrity", db.integrity_problems())
    add("foreign keys", db.foreign_key_violations())
    add("invoice arithmetic", _invoice_arithmetic(conn))
    add("invoice lines", _invoice_line_totals(conn))
    add("allocation bounds", _allocation_bounds(conn))
    add("period moves", _period_moves(conn))
    add("closed bookings", _closed_bookings_with_clocks(conn))
    add("tariff tiers", _tariff_tiers(conn))
    add("audit coverage", _audit_coverage(conn))
    return {
        "ok": all(check["ok"] for check in checks),
        "checks": checks,
        "counts": _counts(conn),
    }


def healthcheck(db: Database) -> dict[str, Any]:
    """A supervisor's view of the ledger: cheap checks, a short payload.

    The Docker HEALTHCHECK and any uptime probe call this rather than the full
    doctor, so it stays fast and only answers the question a restart loop cares
    about: can this ledger serve reads and writes without lying about its own
    arithmetic?
    """
    conn = db.connection
    version_ok = db.schema_version == SCHEMA_VERSION
    integrity = db.integrity_problems()
    checks = {
        "schema_version": version_ok,
        "integrity": not integrity,
        "invoice_arithmetic": not _invoice_arithmetic(conn),
        "tariff_tiers": not _tariff_tiers(conn),
    }
    return {
        "status": "ok" if all(checks.values()) else "degraded",
        "checks": checks,
        "schema_version": db.schema_version,
        "expected_schema_version": SCHEMA_VERSION,
    }


def _invoice_arithmetic(conn: Any) -> list[str]:
    rows = fetch_all(
        conn,
        """
        SELECT number FROM invoices
        WHERE subtotal_cents - discount_cents + vat_cents <> total_cents
        """,
    )
    return [str(row["number"]) for row in rows]


def _invoice_line_totals(conn: Any) -> list[str]:
    """Every invoice's lines must add up to the subtotal it was raised for."""
    rows = fetch_all(
        conn,
        """
        SELECT v.number
        FROM invoices v
        WHERE v.status <> 'void'
          AND v.subtotal_cents <> COALESCE(
              (SELECT sum(l.amount_cents) FROM invoice_lines l WHERE l.invoice_id = v.id), 0)
        """,
    )
    return [str(row["number"]) for row in rows]


def _allocation_bounds(conn: Any) -> list[str]:
    rows = fetch_all(
        conn,
        """
        SELECT v.number
        FROM invoices v
        WHERE COALESCE((SELECT sum(a.amount_cents) FROM payment_allocations a
                        WHERE a.invoice_id = v.id
                          AND a.payment_id NOT IN
                              (SELECT payment_id FROM payment_reversals)), 0) > v.total_cents
        """,
    )
    return [str(row["number"]) for row in rows]


def _period_moves(conn: Any) -> list[str]:
    rows = fetch_all(
        conn,
        """
        SELECT p.id FROM charge_periods p
        WHERE NOT EXISTS (
            SELECT 1 FROM moves m
            WHERE m.container_id = p.container_id
              AND m.booking_id = p.booking_id
              AND m.occurred_on = p.start_on
              AND m.kind IN ('discharge', 'gate_out')
        )
        """,
    )
    return [f"period #{row['id']}" for row in rows]


def _closed_bookings_with_clocks(conn: Any) -> list[str]:
    rows = fetch_all(
        conn,
        """
        SELECT b.code FROM bookings b
        WHERE b.status = 'closed'
          AND EXISTS (
              SELECT 1 FROM moves m JOIN containers c ON c.id = m.container_id
              WHERE m.booking_id = b.id AND c.status IN ('discharged', 'gated_out')
                AND m.booking_id = (SELECT n.booking_id FROM moves n WHERE n.container_id = c.id
                                      ORDER BY n.occurred_on DESC, n.id DESC LIMIT 1)
          )
        """,
    )
    return [str(row["code"]) for row in rows]


def _tariff_tiers(conn: Any) -> list[str]:
    problems: list[str] = []
    for row in fetch_all(conn, "SELECT id, tiers_json FROM tariffs"):
        try:
            load_tiers(row["tiers_json"])
        except (DemurlyError, ValueError):
            problems.append(f"tariff #{row['id']}")
    return problems


def _audit_coverage(conn: Any) -> list[str]:
    """Every mutation family should have left at least one audit row when used."""
    problems: list[str] = []
    for entity, count_sql in _COUNT_FOR_ENTITY.items():
        used = conn.execute(count_sql).fetchone()["total"]
        audited = conn.execute(
            "SELECT count(*) AS total FROM audit_log WHERE entity = :entity", {"entity": entity}
        ).fetchone()["total"]
        if int(used) > 0 and int(audited) == 0:
            problems.append(f"{entity}: {used} row(s) with no audit entry")
    return problems


# Complete statements, never a table name pasted into one: a count that cannot be
# assembled cannot be assembled wrongly.
_COUNT_FOR_ENTITY = {
    "container": "SELECT count(*) AS total FROM containers",
    "booking": "SELECT count(*) AS total FROM bookings",
    "period": "SELECT count(*) AS total FROM charge_periods",
    "invoice": "SELECT count(*) AS total FROM invoices",
}


def _counts(conn: Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    for table, count_sql in COUNT_SQL.items():
        row = conn.execute(count_sql).fetchone()
        counts[table] = int(row["total"]) if row is not None else 0
    return counts


def require_healthy(db: Database) -> None:
    """Refuse to continue when the ledger has structural problems."""
    report = diagnose(db)
    if not report["ok"]:
        broken = [check["check"] for check in report["checks"] if not check["ok"]]
        raise DemurlyError(
            ErrorCode.BACKUP_INTEGRITY,
            "the ledger fails its own checks: " + ", ".join(broken),
            field="db",
        )
