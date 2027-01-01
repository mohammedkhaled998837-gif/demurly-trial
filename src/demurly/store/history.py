"""Read a past desk without changing the ledger.

Report connections shadow mutable registers with connection-local temporary
tables. The permanent money_events view always reads the original journal.
A savepoint removes all temporary objects even when a nested report fails.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from demurly.domain.dates import parse_date
from demurly.store.db import Database
from demurly.store.money_days import APPLIED, LOSSES, movements


@contextmanager
def at_day(db: Database, day: str) -> Iterator[None]:
    conn = db.connection
    if conn.execute("SELECT 1 FROM sqlite_temp_master WHERE name='desk_cutoff'").fetchone():
        yield
        return
    with db.transaction(immediate=False):
        conn.execute("SAVEPOINT report_day")
        try:
            project(conn, day)
            yield
        finally:
            conn.execute("ROLLBACK TO report_day")
            conn.execute("RELEASE report_day")


def project(conn: sqlite3.Connection, day: str) -> None:
    """For a read-only command. No writes or schema changes reach main."""
    day = parse_date(day, field="as_of").isoformat()
    conn.execute("CREATE TEMP TABLE desk_cutoff AS SELECT ? AS day", (day,))
    entries = movements(conn, end=day)
    conn.execute(
        "CREATE TEMP TABLE invoices AS SELECT * FROM main.invoices WHERE issued_on<=?", (day,)
    )
    conn.execute(
        """UPDATE temp.invoices SET voided_on=NULL,status='issued'
                    WHERE voided_on>?""",
        (day,),
    )
    conn.execute("CREATE UNIQUE INDEX temp.bill_id ON invoices(id)")
    settled: dict[int, list[int]] = {}
    for r in entries:
        kind = r["event"]
        if kind not in APPLIED | LOSSES | {"credit_note", "credit_reversal"}:
            continue
        amounts = settled.setdefault(r["invoice_id"], [0, 0, 0])
        amounts[0 if kind in APPLIED else 1 if kind in LOSSES else 2] -= r["cents"]
    for bill in conn.execute("SELECT * FROM invoices WHERE status!='void'").fetchall():
        paid, loss, credit = settled.get(bill["id"], [0, 0, 0])
        if paid >= bill["total_cents"]:
            status = "paid"
        elif paid + loss + credit >= bill["total_cents"]:
            status = "written_off" if loss else "credited"
        else:
            status = "partially_paid" if paid + loss + credit else "issued"
        conn.execute("UPDATE temp.invoices SET status=? WHERE id=?", (status, bill["id"]))
    conn.execute("""CREATE TEMP TABLE invoice_lines AS SELECT l.* FROM main.invoice_lines l
        JOIN temp.invoices i ON i.id=l.invoice_id UNION ALL SELECT a.* FROM main.archived_lines a
        JOIN temp.invoices i ON i.id=a.invoice_id WHERE i.status!='void'""")
    conn.execute(
        "CREATE TEMP TABLE payments AS SELECT * FROM main.payments WHERE received_on<=?", (day,)
    )
    conn.execute(
        """CREATE TEMP TABLE payment_reversals AS SELECT * FROM main.payment_reversals
                  WHERE reversed_on<=?""",
        (day,),
    )
    conn.execute(
        """CREATE TEMP TABLE payment_allocations AS
        SELECT row_number() OVER (ORDER BY payment_id,invoice_id,applied_on) AS id,
               payment_id,invoice_id,sum(amount_cents) AS amount_cents,applied_on
        FROM main.allocation_history WHERE applied_on<=? AND (released_on IS NULL OR released_on>?)
        GROUP BY payment_id,invoice_id,applied_on""",
        (day, day),
    )
    conn.execute(
        """CREATE TEMP TABLE credit_notes AS
        SELECT * FROM main.credit_notes WHERE issued_on<=?""",
        (day,),
    )
    conn.execute(
        """UPDATE temp.credit_notes SET reversed_on=NULL,reversal_reason=NULL
        WHERE reversed_on>?""",
        (day,),
    )
    conn.execute(
        """CREATE TEMP TABLE write_offs AS
        SELECT * FROM main.write_offs WHERE written_on<=?""",
        (day,),
    )
    conn.execute(
        """UPDATE temp.write_offs SET reversed_on=NULL,reversal_reason=NULL
        WHERE reversed_on>?""",
        (day,),
    )
    _registers(conn, day)
    _equipment(conn, day)


def _registers(conn: sqlite3.Connection, day: str) -> None:
    conn.execute(
        """CREATE TEMP TABLE credit_holds AS
        SELECT * FROM main.credit_holds WHERE placed_on<=?""",
        (day,),
    )
    conn.execute(
        """UPDATE temp.credit_holds SET released_on=NULL,released_by=NULL,
        release_reason='' WHERE released_on>?""",
        (day,),
    )
    conn.execute("CREATE TEMP TABLE customers AS SELECT * FROM main.customers")
    conn.execute(
        """UPDATE temp.customers SET active=coalesce((
        SELECT CASE WHEN action='customer.retired' THEN 1
        ELSE json_extract(detail_json,'$.changed.active.from') END
        FROM audit_log WHERE entity_id=customers.id AND substr(ts,1,10)>?
        AND (action='customer.retired' OR (action='customer.updated' AND
            json_extract(detail_json,'$.changed.active.from') IS NOT NULL))
        ORDER BY id LIMIT 1),active)""",
        (day,),
    )
    # Undo edits in reverse audit order, including a limit that was later lifted.
    for entry in conn.execute(
        """SELECT entity_id,detail_json,action FROM audit_log
        WHERE action IN ('customer.updated','customer.limit_changed')
        AND substr(ts,1,10)>? ORDER BY id DESC""",
        (day,),
    ):
        detail = json.loads(entry[1])
        if entry[2] == "customer.limit_changed":
            conn.execute(
                "UPDATE temp.customers SET credit_limit_cents=? WHERE id=?",
                (detail["from_cents"], entry[0]),
            )
            continue
        changes = {k: v["from"] for k, v in detail["changed"].items()}
        changes["id"] = entry[0]
        conn.execute(
            """UPDATE temp.customers SET
            payment_terms_days=coalesce(:payment_terms_days,payment_terms_days),
            credit_limit_cents=coalesce(:credit_limit_cents,credit_limit_cents),
            interest_bp=coalesce(:interest_bp,interest_bp),
            interest_grace_days=coalesce(:interest_grace_days,interest_grace_days),
            vat_bp=coalesce(:vat_bp,vat_bp), vat_number=coalesce(:vat_number,vat_number),
            discount_bp=coalesce(:discount_bp,discount_bp),
            claim_window_days=coalesce(:claim_window_days,claim_window_days)
            WHERE id=:id""",
            dict.fromkeys(
                (
                    "payment_terms_days",
                    "credit_limit_cents",
                    "interest_bp",
                    "interest_grace_days",
                    "vat_bp",
                    "vat_number",
                    "discount_bp",
                    "claim_window_days",
                )
            )
            | changes,
        )
    conn.execute(
        "CREATE TEMP TABLE cheques AS SELECT * FROM main.cheques WHERE received_on<=?", (day,)
    )
    conn.execute(
        """UPDATE temp.cheques SET (due_on,status,settled_on,note)=(
        SELECT due_on,status,settled_on,note FROM cheque_history h
        WHERE h.id=cheques.id AND h.redeposited_on>? ORDER BY rowid LIMIT 1)
        WHERE id IN (SELECT id FROM cheque_history WHERE redeposited_on>?)""",
        (day, day),
    )
    conn.execute(
        """UPDATE temp.cheques SET status='held',settled_on=NULL,replaced_by=NULL,
            note=coalesce((SELECT n.note FROM cheque_notes n WHERE n.cheque_id=cheques.id
                           AND n.changed_on>? ORDER BY n.rowid LIMIT 1),'')
        WHERE settled_on>?""",
        (day, day),
    )
    conn.execute("""UPDATE temp.cheques SET replaced_by=NULL WHERE replaced_by IS NOT NULL
        AND replaced_by NOT IN (SELECT id FROM temp.cheques)""")
    conn.execute("""CREATE TEMP TABLE instalment_plans AS SELECT * FROM main.instalment_plans
        WHERE invoice_id IN (SELECT id FROM invoices)""")
    conn.execute(
        """UPDATE temp.instalment_plans SET cancelled_on=NULL,cancel_reason=''
        WHERE cancelled_on>?""",
        (day,),
    )
    conn.execute("""CREATE TEMP TABLE instalments AS SELECT * FROM main.instalments WHERE
        plan_id IN (SELECT id FROM instalment_plans)""")
    conn.execute("UPDATE temp.instalments SET settled_on=NULL WHERE settled_on>?", (day,))
    conn.execute(
        """UPDATE temp.instalments SET settled_on=(
        SELECT settled_on FROM settled_parts WHERE part_id=instalments.id AND
        settled_on<=? AND reversed_on>? ORDER BY payment_id DESC LIMIT 1)
        WHERE settled_on IS NULL""",
        (day, day),
    )
    conn.execute("""CREATE TEMP TABLE payment_promises AS SELECT * FROM main.payment_promises
        WHERE invoice_id IN (SELECT id FROM invoices)""")
    conn.execute("UPDATE temp.payment_promises SET kept_on=NULL WHERE kept_on>?", (day,))
    conn.execute(
        """UPDATE temp.payment_promises SET broken_on=NULL,broken_reason=''
        WHERE broken_on>?""",
        (day,),
    )


def _equipment(conn: sqlite3.Connection, day: str) -> None:
    conn.execute("CREATE TEMP TABLE moves AS SELECT * FROM main.moves")
    conn.execute(
        """UPDATE temp.moves SET occurred_on=coalesce((SELECT previous_on
        FROM move_changes m WHERE m.move_id=moves.id AND substr(m.changed_at,1,10)>?
        ORDER BY m.id LIMIT 1),occurred_on)""",
        (day,),
    )
    conn.execute("DELETE FROM temp.moves WHERE occurred_on>?", (day,))
    conn.execute("CREATE TEMP TABLE containers AS SELECT * FROM main.containers")
    conn.execute(
        """UPDATE temp.containers SET status=coalesce((SELECT CASE kind
        WHEN 'discharge' THEN 'discharged' WHEN 'empty_return' THEN 'returned'
        ELSE 'gated_out' END FROM moves m WHERE m.container_id=containers.id
        ORDER BY m.id DESC LIMIT 1),'in_transit') WHERE status!='retired' OR id IN (
        SELECT entity_id FROM audit_log WHERE action='container.retired' AND substr(ts,1,10)>?)
        """,
        (day,),
    )
    conn.execute(
        "CREATE TEMP TABLE bookings AS SELECT * FROM main.bookings WHERE opened_on<=?", (day,)
    )
    conn.execute("UPDATE temp.bookings SET status='open',closed_on=NULL WHERE closed_on>?", (day,))
    conn.execute("CREATE TEMP TABLE charge_periods AS SELECT * FROM main.charge_periods")
    conn.execute(
        """UPDATE temp.charge_periods SET
        (start_on,end_on,elapsed_days,free_days,billable_days,amount_cents,status,computed_at,
         tariff_id,customer_tariff_id)=(SELECT start_on,end_on,elapsed_days,free_days,
         billable_days,amount_cents,status,computed_at,tariff_id,customer_tariff_id
         FROM period_history h WHERE h.id=charge_periods.id AND substr(h.changed_at,1,10)>?
         ORDER BY h.rowid LIMIT 1)
        WHERE id IN (SELECT id FROM period_history WHERE substr(changed_at,1,10)>?)""",
        (day, day),
    )
    conn.execute("DELETE FROM temp.charge_periods WHERE end_on>?", (day,))
    conn.execute(
        """CREATE TEMP TABLE period_waivers AS SELECT * FROM main.period_waivers
        WHERE waived_on<=?""",
        (day,),
    )
    conn.execute(
        "CREATE TEMP TABLE disputes AS SELECT * FROM main.disputes WHERE opened_on<=?", (day,)
    )
    conn.execute(
        """UPDATE temp.disputes SET decided_on=NULL,decided_by=NULL,note='',
        status='open',waiver_cents=0 WHERE decided_on>?""",
        (day,),
    )
    conn.execute("""UPDATE temp.charge_periods SET status=CASE
        WHEN id IN (SELECT period_id FROM invoice_lines) THEN 'invoiced'
        WHEN id IN (SELECT period_id FROM disputes WHERE status='open') THEN 'disputed'
        WHEN status='waived' AND amount_cents>coalesce((SELECT sum(waiver_cents)
              FROM disputes WHERE period_id=charge_periods.id AND status='upheld'),0)
              +coalesce((SELECT sum(amount_cents) FROM period_waivers
              WHERE period_id=charge_periods.id),0) THEN 'closed'
        WHEN status IN ('invoiced','disputed') THEN 'closed' ELSE status END""")
    conn.execute("CREATE TEMP TABLE tariffs AS SELECT * FROM main.tariffs")
    conn.execute("CREATE TEMP TABLE customer_tariffs AS SELECT * FROM main.customer_tariffs")
    conn.execute(
        """UPDATE temp.tariffs SET (free_days,day_basis,tiers_json,active)=(
        SELECT free_days,day_basis,tiers_json,active FROM tariff_history h
        WHERE h.source='tariffs' AND h.tariff_id=tariffs.id AND h.day>? ORDER BY id LIMIT 1)
        WHERE id IN (SELECT tariff_id FROM tariff_history WHERE source='tariffs' AND day>?)""",
        (day, day),
    )
    conn.execute(
        """UPDATE temp.customer_tariffs SET (free_days,day_basis,tiers_json,active)=(
        SELECT free_days,day_basis,tiers_json,active FROM tariff_history h
        WHERE h.source='customer_tariffs' AND h.tariff_id=customer_tariffs.id AND h.day>?
        ORDER BY id LIMIT 1) WHERE id IN (SELECT tariff_id FROM tariff_history
        WHERE source='customer_tariffs' AND day>?)""",
        (day, day),
    )
