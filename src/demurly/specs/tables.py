"""The table definitions the first migration creates, grouped by concern.

Separated from the migration catalogue so the history stays readable as a list
of numbered steps rather than a wall of SQL.
"""

from __future__ import annotations

from typing import Final

_BOOKKEEPING: Final = (
    """
    CREATE TABLE schema_migrations (
        version INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        applied_at TEXT NOT NULL
    )
    """,
)

_ORGANISATION: Final = (
    """
    CREATE TABLE locations (
        id INTEGER PRIMARY KEY,
        code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        kind TEXT NOT NULL,
        country_code TEXT,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE holidays (
        id INTEGER PRIMARY KEY,
        location_id INTEGER NOT NULL REFERENCES locations(id),
        day TEXT NOT NULL,
        name TEXT NOT NULL,
        UNIQUE (location_id, day)
    )
    """,
    """
    CREATE TABLE carriers (
        id INTEGER PRIMARY KEY,
        code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE customers (
        id INTEGER PRIMARY KEY,
        code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        billing_email TEXT,
        payment_terms_days INTEGER NOT NULL CHECK (payment_terms_days >= 0),
        discount_bp INTEGER NOT NULL DEFAULT 0 CHECK (discount_bp BETWEEN 0 AND 10000),
        credit_limit_cents INTEGER NOT NULL DEFAULT 0 CHECK (credit_limit_cents >= 0),
        active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
        created_at TEXT NOT NULL
    )
    """,
)

_EQUIPMENT: Final = (
    """
    CREATE TABLE container_types (
        id INTEGER PRIMARY KEY,
        code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        nominal_teu INTEGER NOT NULL CHECK (nominal_teu BETWEEN 1 AND 4),
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE containers (
        id INTEGER PRIMARY KEY,
        number TEXT NOT NULL UNIQUE,
        type_id INTEGER NOT NULL REFERENCES container_types(id),
        carrier_id INTEGER NOT NULL REFERENCES carriers(id),
        status TEXT NOT NULL,
        owner_customer_id INTEGER REFERENCES customers(id),
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX idx_containers_carrier ON containers (carrier_id, status)",
    """
    CREATE TABLE bookings (
        id INTEGER PRIMARY KEY,
        code TEXT NOT NULL UNIQUE,
        customer_id INTEGER NOT NULL REFERENCES customers(id),
        carrier_id INTEGER NOT NULL REFERENCES carriers(id),
        bl_number TEXT NOT NULL,
        vessel TEXT NOT NULL,
        voyage TEXT NOT NULL,
        opened_on TEXT NOT NULL,
        closed_on TEXT,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE moves (
        id INTEGER PRIMARY KEY,
        container_id INTEGER NOT NULL REFERENCES containers(id),
        booking_id INTEGER NOT NULL REFERENCES bookings(id),
        kind TEXT NOT NULL,
        location_id INTEGER NOT NULL REFERENCES locations(id),
        occurred_on TEXT NOT NULL,
        note TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX idx_moves_clock ON moves (container_id, occurred_on, id)",
)

_TARIFFS: Final = (
    """
    CREATE TABLE tariffs (
        id INTEGER PRIMARY KEY,
        carrier_id INTEGER NOT NULL REFERENCES carriers(id),
        container_type_id INTEGER NOT NULL REFERENCES container_types(id),
        charge_kind TEXT NOT NULL,
        free_days INTEGER NOT NULL CHECK (free_days >= 0),
        day_basis TEXT NOT NULL,
        tiers_json TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
        created_at TEXT NOT NULL,
        UNIQUE (carrier_id, container_type_id, charge_kind)
    )
    """,
    """
    CREATE TABLE charge_periods (
        id INTEGER PRIMARY KEY,
        container_id INTEGER NOT NULL REFERENCES containers(id),
        booking_id INTEGER NOT NULL REFERENCES bookings(id),
        charge_kind TEXT NOT NULL,
        tariff_id INTEGER NOT NULL REFERENCES tariffs(id),
        start_on TEXT NOT NULL,
        end_on TEXT NOT NULL,
        elapsed_days INTEGER NOT NULL CHECK (elapsed_days >= 0),
        free_days INTEGER NOT NULL CHECK (free_days >= 0),
        billable_days INTEGER NOT NULL CHECK (billable_days >= 0),
        amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
        status TEXT NOT NULL,
        computed_at TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (container_id, charge_kind, start_on)
    )
    """,
    "CREATE INDEX idx_periods_status ON charge_periods (status, booking_id)",
    """
    CREATE TABLE disputes (
        id INTEGER PRIMARY KEY,
        period_id INTEGER NOT NULL REFERENCES charge_periods(id),
        opened_on TEXT NOT NULL,
        opened_by TEXT NOT NULL,
        reason TEXT NOT NULL,
        status TEXT NOT NULL,
        waiver_cents INTEGER NOT NULL DEFAULT 0 CHECK (waiver_cents >= 0),
        decided_on TEXT,
        decided_by TEXT,
        note TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX idx_disputes_period ON disputes (period_id, status)",
)

_BILLING: Final = (
    """
    CREATE TABLE invoices (
        id INTEGER PRIMARY KEY,
        number TEXT NOT NULL UNIQUE,
        customer_id INTEGER NOT NULL REFERENCES customers(id),
        issued_on TEXT NOT NULL,
        due_on TEXT NOT NULL,
        status TEXT NOT NULL,
        subtotal_cents INTEGER NOT NULL CHECK (subtotal_cents >= 0),
        discount_cents INTEGER NOT NULL CHECK (discount_cents >= 0),
        total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE invoice_lines (
        id INTEGER PRIMARY KEY,
        invoice_id INTEGER NOT NULL REFERENCES invoices(id),
        period_id INTEGER REFERENCES charge_periods(id),
        description TEXT NOT NULL,
        quantity_days INTEGER NOT NULL CHECK (quantity_days > 0),
        unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0),
        amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0)
    )
    """,
    """
    CREATE UNIQUE INDEX ux_invoice_lines_period
        ON invoice_lines (period_id)
        WHERE period_id IS NOT NULL
    """,
    """
    CREATE TABLE payments (
        id INTEGER PRIMARY KEY,
        customer_id INTEGER NOT NULL REFERENCES customers(id),
        received_on TEXT NOT NULL,
        amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
        method TEXT NOT NULL,
        reference TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE payment_allocations (
        id INTEGER PRIMARY KEY,
        payment_id INTEGER NOT NULL REFERENCES payments(id),
        invoice_id INTEGER NOT NULL REFERENCES invoices(id),
        amount_cents INTEGER NOT NULL CHECK (amount_cents > 0)
    )
    """,
)

_GOVERNANCE: Final = (
    """
    CREATE TABLE audit_log (
        id INTEGER PRIMARY KEY,
        ts TEXT NOT NULL,
        actor TEXT NOT NULL CHECK (length(trim(actor)) > 0),
        action TEXT NOT NULL,
        entity TEXT NOT NULL,
        entity_id INTEGER NOT NULL,
        detail_json TEXT NOT NULL
    )
    """,
    "CREATE INDEX idx_audit_entity ON audit_log (entity, entity_id)",
)
