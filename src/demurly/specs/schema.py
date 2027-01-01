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
    Migration(
        28,
        "dated corrections and original billing terms",
        (
            """CREATE TABLE bill_changes (
                id INTEGER PRIMARY KEY,invoice_id INTEGER REFERENCES invoices(id),
                period_id INTEGER REFERENCES charge_periods(id),subtotal_change INTEGER,
                changed_on TEXT NOT NULL)""",
            "ALTER TABLE moves ADD COLUMN recorded_by TEXT",
            "ALTER TABLE invoices ADD COLUMN terms_days INTEGER",
            "ALTER TABLE invoices ADD COLUMN interest_through TEXT",
            "UPDATE invoices SET interest_through=issued_on WHERE kind='interest'",
            "ALTER TABLE invoices ADD COLUMN voided_on TEXT",
            "ALTER TABLE invoices ADD COLUMN vat_bp INTEGER",
            "ALTER TABLE invoices ADD COLUMN discount_bp INTEGER",
            "ALTER TABLE invoices ADD COLUMN vat_number TEXT",
            "ALTER TABLE invoices ADD COLUMN correction_period INTEGER "
            "REFERENCES charge_periods(id)",
            "ALTER TABLE invoices ADD COLUMN corrects INTEGER REFERENCES invoices(id)",
            "ALTER TABLE credit_notes ADD COLUMN correction_vat INTEGER",
            "ALTER TABLE payment_allocations ADD COLUMN applied_on TEXT",
            """CREATE TABLE released_allocations (
                id INTEGER PRIMARY KEY, payment_id INTEGER REFERENCES payments(id),
                invoice_id INTEGER REFERENCES invoices(id), amount_cents INTEGER NOT NULL,
                applied_on TEXT, released_on TEXT NOT NULL)""",
            """CREATE TABLE move_changes (
                id INTEGER PRIMARY KEY, move_id INTEGER NOT NULL REFERENCES moves(id),
                previous_on TEXT NOT NULL, occurred_on TEXT NOT NULL,
                changed_at TEXT NOT NULL, actor TEXT NOT NULL, reason TEXT NOT NULL)""",
            """CREATE TABLE period_terms (
                period_id INTEGER PRIMARY KEY REFERENCES charge_periods(id),
                day_basis TEXT, tiers_json TEXT)""",
            """CREATE VIEW pricing_terms AS
               SELECT p.id AS period_id, coalesce(n.day_basis,t.day_basis) AS day_basis,
                   coalesce(n.tiers_json,t.tiers_json) AS tiers_json
               FROM charge_periods p JOIN tariffs t ON t.id=p.tariff_id
               LEFT JOIN customer_tariffs n ON n.id=p.customer_tariff_id""",
            "INSERT INTO period_terms SELECT * FROM pricing_terms",
            """CREATE TRIGGER capture_terms AFTER INSERT ON charge_periods BEGIN
                INSERT INTO period_terms SELECT * FROM pricing_terms WHERE period_id=new.id;
            END""",
            """CREATE TRIGGER revise_terms AFTER UPDATE OF tariff_id ON charge_periods BEGIN
                INSERT OR REPLACE INTO period_terms
                SELECT * FROM pricing_terms WHERE period_id=new.id;
            END""",
            """CREATE TABLE period_history AS SELECT p.*, '' AS changed_at
                FROM charge_periods p WHERE 0""",
            """CREATE TABLE archived_lines AS SELECT * FROM invoice_lines WHERE 0""",
            """CREATE TRIGGER keep_lines BEFORE DELETE ON invoice_lines BEGIN
               INSERT INTO archived_lines SELECT * FROM invoice_lines WHERE id=old.id;
            END""",
            """CREATE TRIGGER bill_terms AFTER INSERT ON invoices BEGIN
               UPDATE invoices SET
               terms_days=(SELECT payment_terms_days FROM customers WHERE id=new.customer_id),
               vat_bp=CASE WHEN new.kind='interest' THEN 0 ELSE
                   (SELECT vat_bp FROM customers WHERE id=new.customer_id) END,
               discount_bp=CASE WHEN new.kind='interest' THEN 0 ELSE
                   (SELECT discount_bp FROM customers WHERE id=new.customer_id) END,
               vat_number=(SELECT vat_number FROM customers WHERE id=new.customer_id)
               WHERE id=new.id;
            END""",
            """UPDATE invoices SET voided_on=(SELECT substr(ts,1,10) FROM audit_log
               WHERE action='invoice.voided' AND entity_id=invoices.id ORDER BY id LIMIT 1)
               WHERE status='void'""",
            """UPDATE moves SET recorded_by=(SELECT actor FROM audit_log
               WHERE entity_id=moves.container_id AND action='move.'||moves.kind
               AND json_extract(detail_json,'$.booking')=
               (SELECT code FROM bookings WHERE id=moves.booking_id)
               AND json_extract(detail_json,'$.on')=moves.occurred_on
               ORDER BY id LIMIT 1)""",
            """CREATE TABLE tariff_history (
                id INTEGER PRIMARY KEY,source TEXT,tariff_id INTEGER,day TEXT,
                free_days INTEGER,day_basis TEXT,tiers_json TEXT,active INTEGER)""",
            """CREATE TABLE cheque_notes (
                cheque_id INTEGER REFERENCES cheques(id),note TEXT,changed_on TEXT)""",
            """CREATE TRIGGER save_cheque_note BEFORE UPDATE OF settled_on ON cheques
                WHEN old.status='held' AND new.settled_on IS NOT NULL BEGIN
                INSERT INTO cheque_notes VALUES (old.id,old.note,new.settled_on);
            END""",
            """CREATE TABLE cheque_history AS SELECT *,'' AS redeposited_on
                FROM cheques WHERE 0""",
            "ALTER TABLE credit_notes ADD COLUMN tax_cents INTEGER",
            """UPDATE credit_notes SET tax_cents=(SELECT cast(round(
                1.0*credit_notes.amount_cents*v.vat_cents/nullif(v.total_cents,0)) AS INTEGER)
                FROM invoices v WHERE v.id=credit_notes.invoice_id)""",
            """CREATE TRIGGER credit_tax AFTER INSERT ON credit_notes BEGIN
                UPDATE credit_notes SET tax_cents=(
                    SELECT CASE WHEN new.amount_cents=remaining THEN tax
                        ELSE min(tax,cast(round(1.0*new.amount_cents*vat_cents/
                                                nullif(total_cents,0)) AS INTEGER)) END
                    FROM (SELECT v.vat_cents,v.total_cents,
                        v.total_cents-coalesce(sum(c.amount_cents),0) AS remaining,
                        v.vat_cents-coalesce(sum(coalesce(c.correction_vat,c.tax_cents)),0) AS tax
                        FROM invoices v LEFT JOIN credit_notes c ON c.invoice_id=v.id
                        AND c.id!=new.id AND c.reversed_on IS NULL WHERE v.id=new.invoice_id))
                    WHERE id=new.id;
            END""",
            """CREATE VIEW allocation_history AS
               SELECT payment_id,invoice_id,amount_cents,applied_on,NULL AS released_on
               FROM payment_allocations UNION ALL
               SELECT payment_id,invoice_id,amount_cents,applied_on,released_on
               FROM released_allocations""",
            """CREATE TABLE settled_parts (
                payment_id INTEGER REFERENCES payments(id),
                part_id INTEGER REFERENCES instalments(id),
                settled_on TEXT NOT NULL, reversed_on TEXT, PRIMARY KEY(payment_id,part_id))""",
            """CREATE VIEW money_events AS
                SELECT issued_on AS day,'invoice' AS event,customer_id,id AS invoice_id,
                    NULL AS payment_id,total_cents AS cents,vat_cents AS tax,
                    discount_cents AS discount,id AS source_id FROM invoices
                UNION ALL SELECT voided_on,'void',customer_id,id,NULL,-total_cents,-vat_cents,
                    -discount_cents,id FROM invoices WHERE voided_on IS NOT NULL
                UNION ALL SELECT c.issued_on,'credit_note',v.customer_id,v.id,NULL,
                    -c.amount_cents,-coalesce(c.correction_vat,c.tax_cents,0),0,c.id
                    FROM credit_notes c JOIN invoices v ON v.id=c.invoice_id
                UNION ALL SELECT c.reversed_on,'credit_reversal',v.customer_id,v.id,NULL,
                    c.amount_cents,coalesce(c.correction_vat,c.tax_cents,0),0,c.id
                    FROM credit_notes c JOIN invoices v ON v.id=c.invoice_id
                    WHERE c.reversed_on IS NOT NULL
                UNION ALL SELECT w.written_on,'write_off',v.customer_id,v.id,NULL,
                    -w.amount_cents,0,0,w.id FROM write_offs w JOIN invoices v ON v.id=w.invoice_id
                UNION ALL SELECT w.reversed_on,'write_off_reversal',v.customer_id,v.id,NULL,
                    w.amount_cents,0,0,w.id FROM write_offs w JOIN invoices v ON v.id=w.invoice_id
                    WHERE w.reversed_on IS NOT NULL
                UNION ALL SELECT received_on,'receipt',customer_id,NULL,id,amount_cents,0,0,id
                    FROM payments
                UNION ALL SELECT r.reversed_on,'return',p.customer_id,NULL,p.id,
                    -p.amount_cents,0,0,r.id FROM payment_reversals r
                    JOIN payments p ON p.id=r.payment_id
                UNION ALL SELECT a.applied_on,'allocation',p.customer_id,a.invoice_id,p.id,
                    -a.amount_cents,0,0,p.id FROM allocation_history a
                    JOIN payments p ON p.id=a.payment_id
                    WHERE NOT EXISTS (SELECT 1 FROM payment_reversals r
                        WHERE r.payment_id=p.id AND r.reversed_on<a.applied_on)
                UNION ALL SELECT CASE WHEN r.reversed_on<a.released_on THEN r.reversed_on
                    ELSE coalesce(a.released_on,r.reversed_on) END,'release',
                    p.customer_id,a.invoice_id,p.id,a.amount_cents,0,0,p.id
                    FROM allocation_history a JOIN payments p ON p.id=a.payment_id
                    LEFT JOIN payment_reversals r ON r.payment_id=p.id
                    WHERE (a.released_on IS NOT NULL OR r.reversed_on IS NOT NULL)
                      AND a.applied_on IS NOT NULL
                      AND (r.reversed_on IS NULL OR r.reversed_on>=a.applied_on)
                UNION ALL SELECT w.waived_on,'waiver',b.customer_id,NULL,NULL,-w.amount_cents,
                    0,0,w.id FROM period_waivers w JOIN charge_periods p ON p.id=w.period_id
                    JOIN bookings b ON b.id=p.booking_id
                UNION ALL SELECT d.decided_on,'dispute_waiver',b.customer_id,NULL,NULL,
                    -d.waiver_cents,0,0,d.id FROM disputes d
                    JOIN charge_periods p ON p.id=d.period_id
                    JOIN bookings b ON b.id=p.booking_id WHERE d.status='upheld'
                UNION ALL SELECT received_on,'cheque',customer_id,NULL,NULL,amount_cents,0,0,id
                    FROM cheques
                UNION ALL SELECT settled_on,'cheque_'||status,customer_id,NULL,NULL,
                    -amount_cents,0,0,id FROM cheques WHERE settled_on IS NOT NULL
                UNION ALL SELECT settled_on,'cheque_'||status,customer_id,NULL,NULL,
                    -amount_cents,0,0,id FROM cheque_history
                UNION ALL SELECT redeposited_on,CASE status WHEN 'cleared'
                    THEN 'cheque_returned' ELSE 'cheque_redeposited' END,customer_id,NULL,NULL,
                    amount_cents,0,0,id FROM cheque_history
                UNION ALL SELECT i.settled_on,'instalment',v.customer_id,v.id,NULL,
                    i.amount_cents,0,0,i.id FROM instalments i
                    JOIN instalment_plans p ON p.id=i.plan_id JOIN invoices v ON v.id=p.invoice_id
                    WHERE i.settled_on IS NOT NULL
                UNION ALL SELECT s.settled_on,'instalment',v.customer_id,v.id,s.payment_id,
                    i.amount_cents,0,0,i.id FROM settled_parts s
                    JOIN instalments i ON i.id=s.part_id
                    JOIN instalment_plans p ON p.id=i.plan_id JOIN invoices v ON v.id=p.invoice_id
                    WHERE s.reversed_on IS NOT NULL
                UNION ALL SELECT s.reversed_on,'instalment_return',v.customer_id,v.id,s.payment_id,
                    -i.amount_cents,0,0,i.id FROM settled_parts s
                    JOIN instalments i ON i.id=s.part_id
                    JOIN instalment_plans p ON p.id=i.plan_id JOIN invoices v ON v.id=p.invoice_id
                    WHERE s.reversed_on IS NOT NULL""",
            """CREATE VIEW revenue_events AS SELECT e.day AS issued_on,e.customer_id,
                e.invoice_id AS id,e.cents AS total_cents,e.tax AS vat_cents,
                e.discount AS discount_cents,e.cents-e.tax+e.discount AS subtotal_cents,
                e.event,(e.event='invoice') AS issued FROM money_events e
                WHERE event IN ('invoice','void','credit_note','credit_reversal')""",
            """CREATE VIEW line_events AS
                SELECT v.id,v.customer_id,v.issued_on,l.period_id,l.amount_cents
                FROM invoices v JOIN (SELECT * FROM invoice_lines UNION ALL
                    SELECT * FROM archived_lines) l ON l.invoice_id=v.id
                UNION ALL SELECT v.id,v.customer_id,v.voided_on,l.period_id,-l.amount_cents
                FROM invoices v JOIN archived_lines l ON l.invoice_id=v.id
                UNION ALL SELECT v.id,v.customer_id,b.changed_on,b.period_id,b.subtotal_change
                FROM bill_changes b JOIN invoices v ON v.id=b.invoice_id""",
        ),
    ),
)

SCHEMA_VERSION: Final = MIGRATIONS[-1].version
