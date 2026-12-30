"""The tables a manifest counts and the doctor inspects, in one place.

Both the backup manifest and the doctor need the same list; keeping two copies
is how a new table silently stops being counted.
"""

from __future__ import annotations

COUNTED_TABLES = (
    "locations",
    "carriers",
    "customers",
    "container_types",
    "containers",
    "bookings",
    "moves",
    "tariffs",
    "charge_periods",
    "disputes",
    "invoices",
    "invoice_lines",
    "payments",
    "payment_allocations",
    "payment_reversals",
    "credit_notes",
    "customer_tariffs",
    "booking_free_days",
    "holidays",
    "audit_log",
)

# One complete statement per counted table, built once from the literal tuple above.
COUNT_SQL = {table: f"SELECT count(*) AS total FROM {table}" for table in COUNTED_TABLES}
