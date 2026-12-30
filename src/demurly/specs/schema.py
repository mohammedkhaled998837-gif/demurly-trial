"""Append-only schema catalogue.

Migrations are numbered from 1 and must stay contiguous. Each one is applied in
its own transaction and recorded; a gap or a mismatch between the recorded
history and this catalogue is a hard refusal, because a half-migrated ledger is
worse than a stopped one.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from demurly.specs.tables import (
    _BILLING,
    _BOOKKEEPING,
    _EQUIPMENT,
    _GOVERNANCE,
    _ORGANISATION,
    _TARIFFS,
)


@dataclass(frozen=True)
class Migration:
    """One numbered, atomic step of the schema."""

    version: int
    name: str
    statements: tuple[str, ...]


MIGRATIONS: Final[tuple[Migration, ...]] = (
    Migration(
        1,
        "initial ledger",
        _BOOKKEEPING + _ORGANISATION + _EQUIPMENT + _TARIFFS + _BILLING + _GOVERNANCE,
    ),
    Migration(
        2,
        "booking free-day adjustments",
        (
            """
            CREATE TABLE booking_free_days (
                id INTEGER PRIMARY KEY,
                booking_id INTEGER NOT NULL REFERENCES bookings(id),
                charge_kind TEXT NOT NULL,
                days INTEGER NOT NULL CHECK (days BETWEEN -365 AND 365),
                reason TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_free_days_booking ON booking_free_days (booking_id, charge_kind)",
        ),
    ),
    Migration(
        3,
        "invoice credit notes",
        (
            """
            CREATE TABLE credit_notes (
                id INTEGER PRIMARY KEY,
                invoice_id INTEGER NOT NULL REFERENCES invoices(id),
                issued_on TEXT NOT NULL,
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                reason TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_credit_notes_invoice ON credit_notes (invoice_id)",
        ),
    ),
    Migration(
        4,
        "negotiated customer tariffs",
        (
            """
            CREATE TABLE customer_tariffs (
                id INTEGER PRIMARY KEY,
                customer_id INTEGER NOT NULL REFERENCES customers(id),
                container_type_id INTEGER NOT NULL REFERENCES container_types(id),
                charge_kind TEXT NOT NULL,
                free_days INTEGER NOT NULL CHECK (free_days BETWEEN 0 AND 365),
                day_basis TEXT NOT NULL,
                tiers_json TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                UNIQUE (customer_id, container_type_id, charge_kind)
            )
            """,
            "CREATE INDEX idx_customer_tariffs_customer ON customer_tariffs (customer_id)",
            "ALTER TABLE charge_periods ADD COLUMN customer_tariff_id INTEGER",
        ),
    ),
    Migration(
        5,
        "payment reversals",
        (
            """
            CREATE TABLE payment_reversals (
                id INTEGER PRIMARY KEY,
                payment_id INTEGER NOT NULL REFERENCES payments(id),
                reversed_on TEXT NOT NULL,
                reason TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            "CREATE UNIQUE INDEX ux_payment_reversals_payment ON payment_reversals (payment_id)",
        ),
    ),
    Migration(
        6,
        "invoice write-offs",
        (
            """
            CREATE TABLE write_offs (
                id INTEGER PRIMARY KEY,
                invoice_id INTEGER NOT NULL REFERENCES invoices(id),
                written_on TEXT NOT NULL,
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                reason TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_write_offs_invoice ON write_offs (invoice_id)",
        ),
    ),
    Migration(
        7,
        "clock stops",
        (
            """
            CREATE TABLE clock_stops (
                id INTEGER PRIMARY KEY,
                container_id INTEGER NOT NULL REFERENCES containers(id),
                booking_id INTEGER NOT NULL REFERENCES bookings(id),
                charge_kind TEXT NOT NULL,
                start_on TEXT NOT NULL,
                end_on TEXT NOT NULL,
                reason TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                CHECK (end_on >= start_on)
            )
            """,
            "CREATE INDEX idx_clock_stops_clock "
            "ON clock_stops (container_id, booking_id, charge_kind)",
        ),
    ),
    Migration(
        8,
        "period waivers",
        (
            """
            CREATE TABLE period_waivers (
                id INTEGER PRIMARY KEY,
                period_id INTEGER NOT NULL REFERENCES charge_periods(id),
                waived_on TEXT NOT NULL,
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                reason TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_period_waivers_period ON period_waivers (period_id)",
        ),
    ),
    Migration(
        9,
        "customer claim window",
        ("ALTER TABLE customers ADD COLUMN claim_window_days INTEGER NOT NULL DEFAULT 0",),
    ),
    Migration(
        10,
        "invoice VAT",
        (
            "ALTER TABLE customers ADD COLUMN vat_bp INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE invoices ADD COLUMN vat_cents INTEGER NOT NULL DEFAULT 0",
        ),
    ),
    Migration(
        11,
        "dispute response deadline",
        ("ALTER TABLE disputes ADD COLUMN respond_by TEXT",),
    ),
    Migration(
        12,
        "customer VAT number",
        ("ALTER TABLE customers ADD COLUMN vat_number TEXT NOT NULL DEFAULT ''",),
    ),
    Migration(
        13,
        "invoice kind",
        ("ALTER TABLE invoices ADD COLUMN kind TEXT NOT NULL DEFAULT 'charges'",),
    ),
    Migration(
        14,
        "customer interest rate",
        ("ALTER TABLE customers ADD COLUMN interest_bp INTEGER NOT NULL DEFAULT 0",),
    ),
    Migration(
        15,
        "customer interest grace days",
        ("ALTER TABLE customers ADD COLUMN interest_grace_days INTEGER NOT NULL DEFAULT 0",),
    ),
    Migration(
        16,
        "interest lines name the invoice they charge for",
        (
            "ALTER TABLE invoice_lines ADD COLUMN source_invoice_id INTEGER",
            """
            UPDATE invoice_lines
            SET source_invoice_id = (
                SELECT i.id FROM invoices i
                WHERE invoice_lines.description LIKE 'Interest on ' || i.number || ' for %'
            )
            WHERE source_invoice_id IS NULL AND description LIKE 'Interest on %'
            """,
        ),
    ),
    Migration(
        17,
        "credit notes and write-offs can be reversed",
        (
            "ALTER TABLE credit_notes ADD COLUMN reversed_on TEXT",
            "ALTER TABLE credit_notes ADD COLUMN reversal_reason TEXT",
            "ALTER TABLE write_offs ADD COLUMN reversed_on TEXT",
            "ALTER TABLE write_offs ADD COLUMN reversal_reason TEXT",
        ),
    ),
    Migration(
        18,
        "payment promises",
        (
            """
            CREATE TABLE payment_promises (
                id INTEGER PRIMARY KEY,
                invoice_id INTEGER NOT NULL REFERENCES invoices(id),
                promised_on TEXT NOT NULL,
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                note TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                kept_on TEXT,
                broken_on TEXT,
                broken_reason TEXT NOT NULL DEFAULT ''
            )
            """,
            "CREATE INDEX idx_promises_invoice ON payment_promises (invoice_id, promised_on)",
        ),
    ),
    Migration(
        19,
        "credit holds",
        (
            """
            CREATE TABLE credit_holds (
                id INTEGER PRIMARY KEY,
                customer_id INTEGER NOT NULL REFERENCES customers(id),
                reason TEXT NOT NULL,
                placed_on TEXT NOT NULL,
                placed_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                released_on TEXT,
                released_by TEXT,
                release_reason TEXT NOT NULL DEFAULT ''
            )
            """,
            "CREATE INDEX idx_credit_holds_customer ON credit_holds (customer_id, released_on)",
        ),
    ),
    Migration(
        20,
        "the exposure a credit hold was placed on",
        ("ALTER TABLE credit_holds ADD COLUMN exposure_cents INTEGER NOT NULL DEFAULT 0",),
    ),
    Migration(
        21,
        "customer segment",
        ("ALTER TABLE customers ADD COLUMN segment TEXT NOT NULL DEFAULT ''",),
    ),
    Migration(
        22,
        "promise chases",
        (
            """
            CREATE TABLE promise_chases (
                id INTEGER PRIMARY KEY,
                promise_id INTEGER NOT NULL REFERENCES payment_promises(id),
                chased_on TEXT NOT NULL,
                channel TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                next_on TEXT,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_promise_chases ON promise_chases (promise_id, chased_on)",
        ),
    ),
    Migration(
        23,
        "credit policy per segment",
        (
            """
            CREATE TABLE segment_policies (
                segment TEXT PRIMARY KEY,
                payment_terms_days INTEGER NOT NULL CHECK (payment_terms_days BETWEEN 0 AND 365),
                credit_limit_cents INTEGER NOT NULL CHECK (credit_limit_cents >= 0),
                claim_window_days INTEGER NOT NULL DEFAULT 0,
                updated_by TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
        ),
    ),
    Migration(
        24,
        "instalment plans",
        (
            """
            CREATE TABLE instalment_plans (
                id INTEGER PRIMARY KEY,
                invoice_id INTEGER NOT NULL REFERENCES invoices(id),
                created_on TEXT NOT NULL,
                created_by TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                cancelled_on TEXT,
                cancel_reason TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE instalments (
                id INTEGER PRIMARY KEY,
                plan_id INTEGER NOT NULL REFERENCES instalment_plans(id),
                due_on TEXT NOT NULL,
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                settled_on TEXT
            )
            """,
            "CREATE INDEX idx_instalments_plan ON instalments (plan_id, due_on)",
            "CREATE UNIQUE INDEX idx_plan_invoice ON instalment_plans (invoice_id)",
        ),
    ),
    Migration(
        25,
        "cheque register",
        (
            """
            CREATE TABLE cheques (
                id INTEGER PRIMARY KEY,
                customer_id INTEGER NOT NULL REFERENCES customers(id),
                received_on TEXT NOT NULL,
                due_on TEXT NOT NULL,
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                reference TEXT NOT NULL,
                bank TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL CHECK (
                    status IN ('held', 'cleared', 'bounced', 'cancelled')
                ),
                settled_on TEXT,
                note TEXT NOT NULL DEFAULT '',
                recorded_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX idx_cheques_customer ON cheques (customer_id, due_on)",
            "CREATE INDEX idx_cheques_status ON cheques (status, due_on)",
            "CREATE UNIQUE INDEX idx_cheque_reference ON cheques (customer_id, reference)",
        ),
    ),
    Migration(
        26,
        "cheque replacement",
        ("ALTER TABLE cheques ADD COLUMN replaced_by INTEGER REFERENCES cheques(id)",),
    ),
    Migration(
        27,
        "one open plan per invoice",
        (
            "DROP INDEX idx_plan_invoice",
            """
            CREATE UNIQUE INDEX idx_plan_invoice_open
            ON instalment_plans (invoice_id) WHERE cancelled_on IS NULL
            """,
        ),
    ),
)

SCHEMA_VERSION: Final = MIGRATIONS[-1].version
