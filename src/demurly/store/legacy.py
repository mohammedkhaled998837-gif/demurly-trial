"""Reconstruct terms and applications while upgrading the pre-history ledger."""

import json
import sqlite3


def recover_terms(conn: sqlite3.Connection) -> None:
    """Give every old invoice the customer terms that stood when it was issued.

    The audit log holds the previous value of each later change, so the terms are
    walked back from today. A tariff revised after a period was priced has lost its
    tiers: that period is marked as unknown, never filled with a guess.
    """
    for bill in conn.execute("SELECT * FROM invoices"):
        terms = dict(
            conn.execute("SELECT * FROM customers WHERE id=?", (bill["customer_id"],)).fetchone()
        )
        for event in conn.execute(
            """
            SELECT detail_json FROM audit_log WHERE action='customer.updated' AND entity_id=?
            AND id > (SELECT id FROM audit_log WHERE entity='invoice' AND entity_id=?
                       AND action IN ('invoice.created','invoice.interest_charged') LIMIT 1)
            ORDER BY id DESC""",
            (bill["customer_id"], bill["id"]),
        ):
            for key, change in json.loads(event[0])["changed"].items():
                terms[key] = change["from"]
        conn.execute(
            "UPDATE invoices SET discount_bp=?,vat_bp=?,vat_number=?,terms_days=? WHERE id=?",
            (
                terms["discount_bp"],
                terms["vat_bp"],
                terms["vat_number"],
                terms["payment_terms_days"],
                bill["id"],
            ),
        )
    # A revised pre-upgrade tariff destroyed the old tier boundaries.
    conn.execute("""UPDATE period_terms SET tiers_json=NULL WHERE period_id IN (
        SELECT p.id FROM charge_periods p JOIN audit_log a ON
          (p.customer_tariff_id IS NULL AND a.action='tariff.revised' AND a.entity_id=p.tariff_id)
          OR (a.action='customer_tariff.revised' AND a.entity_id=p.customer_tariff_id)
        WHERE a.id>(SELECT max(id) FROM audit_log WHERE entity_id=p.id
          AND action IN ('period.computed','period.recomputed','period.repriced')))""")
    _recover_cheques(conn)
    for payment in conn.execute("SELECT * FROM payments"):
        _recover_applications(conn, payment)


def _recover_applications(conn: sqlite3.Connection, payment: sqlite3.Row) -> None:
    """Date what one receipt settled, and keep what was released again.

    Apply and unapply are paired in audit order. Only the original split has no
    separate application record and takes the receipt's day.
    """
    events = conn.execute(
        """SELECT action,ts,detail_json FROM audit_log
        WHERE entity='payment' AND entity_id=? ORDER BY id""",
        (payment["id"],),
    )
    original = None
    pending: dict[tuple[str, int], list[str]] = {}
    for event in events:
        action = event["action"]
        if action == "payment.received":
            original = payment["received_on"]
        if action not in {"payment.applied", "payment.unapplied"}:
            continue
        detail = json.loads(event["detail_json"])
        key = (detail["invoice"], detail["amount_cents"])
        days = pending.setdefault(key, [])
        if action == "payment.applied":
            days.append(event["ts"][:10])
            continue
        day = days.pop(0) if days else original
        conn.execute(
            """INSERT INTO released_allocations
          (payment_id,invoice_id,amount_cents,applied_on,released_on)
          SELECT ?,id,?,max(?,issued_on),? FROM invoices WHERE number=?""",
            (payment["id"], key[1], day, event["ts"][:10], key[0]),
        )
    for allocation in conn.execute(
        """SELECT a.*,v.number,v.issued_on FROM payment_allocations a
        JOIN invoices v ON v.id=a.invoice_id WHERE payment_id=? ORDER BY a.id DESC""",
        (payment["id"],),
    ):
        days = pending.get((allocation["number"], allocation["amount_cents"]), [])
        day = days.pop() if days else original
        conn.execute(
            "UPDATE payment_allocations SET applied_on=max(?,?) WHERE id=?",
            (day, allocation["issued_on"], allocation["id"]),
        )


def _recover_cheques(conn: sqlite3.Connection) -> None:
    """An old redeposit overwrote the preceding return and maturity."""
    due: dict[int, str] = {}
    bounced: dict[int, tuple[str, str]] = {}
    for event in conn.execute("""SELECT action,ts,detail_json FROM audit_log WHERE action IN
        ('cheque.recorded','cheque.bounced','cheque.redeposited') ORDER BY id"""):
        detail = json.loads(event["detail_json"])
        cheque = detail["cheque"]
        day = event["ts"][:10]
        if event["action"] == "cheque.bounced":
            bounced[cheque] = (detail.get("on") or day, detail.get("reason", ""))
        elif event["action"] == "cheque.redeposited":
            returned, reason = bounced.pop(cheque, (None, ""))
            conn.execute(
                "INSERT INTO cheque_history SELECT *,? FROM cheques WHERE id=?",
                (detail.get("redeposited_on") or day, cheque),
            )
            conn.execute(
                """UPDATE cheque_history SET status='bounced',due_on=?,note=?,
                settled_on=?,replaced_by=NULL WHERE rowid=last_insert_rowid() AND id=?""",
                (due.get(cheque), reason, returned, cheque),
            )
        if "due_on" in detail:
            due[cheque] = detail["due_on"]
