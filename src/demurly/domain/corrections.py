"""Correct the physical record and settle only the change in the bill."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from demurly.domain.clock import ClockWindow, find_window, price_window, resolve_tariffs
from demurly.domain.containers import normalise_container_number
from demurly.domain.dates import event_date
from demurly.domain.identifiers import require_text
from demurly.domain.invoice_reads import next_invoice_number
from demurly.domain.money import apply_basis_points, format_cents
from demurly.domain.payments import refresh_invoice_status
from demurly.domain.period_admin import remember_terms
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, billing, equipment, periods, receipts, waivers
from demurly.store.db import Database, utc_now

CLOCKS = {
    "discharge": ("demurrage",),
    "gate_out": ("demurrage", "detention"),
    "gate_in": (),
    "empty_return": ("detention",),
}


def correct_move(
    db: Database,
    *,
    actor: str,
    reason: str,
    occurred_on: str,
    move_id: int | None = None,
    container_number: str | None = None,
    booking_code: str | None = None,
    kind: str | None = None,
) -> dict[str, Any]:
    actor = audit.require_actor(actor)
    reason = require_text(reason, field="reason", limit=500)
    day = event_date(occurred_on, field="on").isoformat()
    stamp = utc_now()
    with db.transaction() as conn:
        number = normalise_container_number(container_number) if container_number else None
        if move_id is None and not (number and booking_code and kind):
            raise DemurlyError(
                ErrorCode.MISSING_FIELD,
                "Use move list, then move correct --id ID or pass --container --booking --kind.",
            )
        matches = conn.execute(
            """SELECT m.*,c.number,b.code FROM moves m
            JOIN containers c ON c.id=m.container_id JOIN bookings b ON b.id=m.booking_id
            WHERE (:id IS NULL OR m.id=:id) AND (:number IS NULL OR c.number=:number)
            AND (:code IS NULL OR b.code=upper(:code)) AND (:kind IS NULL OR m.kind=:kind)""",
            {"id": move_id, "number": number, "code": booking_code, "kind": kind},
        ).fetchall()
        if len(matches) != 1:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                "Select one move. Use move list then move correct --id ID --on DAY "
                "--actor CLERK --reason REASON.",
            )
        move = matches[0]
        affected = CLOCKS[move["kind"]]
        blockers = []
        for other in conn.execute(
            """SELECT * FROM moves WHERE container_id=?
            AND ((id<? AND occurred_on>?) OR (id>? AND occurred_on<?)) ORDER BY id""",
            (move["container_id"], move["id"], day, move["id"], day),
        ):
            blockers.append(
                f"{other['kind']} #{other['id']} on {other['occurred_on']} "
                f"(check move list, then move correct --id {other['id']} --on DAY "
                "--reason REASON --actor CLERK)"
            )
        rows = {
            p["charge_kind"]: dict(p)
            for p in conn.execute(
                """
            SELECT p.*,t.day_basis,t.tiers_json FROM charge_periods p
            JOIN period_terms t ON t.period_id=p.id
            WHERE p.container_id=? AND p.booking_id=? AND p.status!='void'""",
                (move["container_id"], move["booking_id"]),
            )
            if p["charge_kind"] in affected
        }
        for p in rows.values():
            if p["tiers_json"] is None:
                blockers.append(
                    f"Period #{p['id']} lacks the old tariff tiers. "
                    "Check the backup with demurly --db BACKUP tariff list before correcting"
                )
            for claim in conn.execute(
                "SELECT id FROM disputes WHERE period_id=? AND status='open'", (p["id"],)
            ):
                blockers.append(
                    f"{p['charge_kind']} period #{p['id']} has open dispute "
                    f"#{claim[0]}. Use dispute decide --id {claim[0]} --decision DECISION "
                    f"--decided {stamp[:10]} --actor REVIEWER"
                )
        if blockers:
            raise DemurlyError(
                ErrorCode.EVENT_ORDER,
                ". ".join(blockers)
                + f". Retry move correct --id {move['id']} with the verified day.",
            )
        conn.execute(
            """INSERT INTO move_changes
            (move_id,previous_on,occurred_on,changed_at,actor,reason) VALUES (?,?,?,?,?,?)""",
            (move["id"], move["occurred_on"], day, stamp, actor, reason),
        )
        conn.execute("UPDATE moves SET occurred_on=? WHERE id=?", (day, move["id"]))
        results = [
            _correct_period(conn, rows[k], move, stamp[:10], actor, reason)
            if k in rows
            else {"clock": k, "status": "not computed"}
            for k in affected
        ]
        detail = {
            "id": move["id"],
            "kind": move["kind"],
            "previous_on": move["occurred_on"],
            "occurred_on": day,
            "actor": actor,
            "reason": reason,
            "changed_at": stamp,
            "clocks": results,
        }
        audit.record(
            conn,
            actor=actor,
            action="move.corrected",
            entity="move",
            entity_id=move["id"],
            detail=detail,
        )
        return detail


def _correct_period(
    conn: sqlite3.Connection,
    p: dict[str, Any],
    move: sqlite3.Row,
    day: str,
    actor: str,
    reason: str,
) -> dict[str, Any]:
    pid = p["id"]
    kind = ChargeKind(p["charge_kind"])
    window = find_window(
        conn, container_id=p["container_id"], booking_id=p["booking_id"], kind=kind
    )
    container = equipment.get_container(conn, move["number"])
    booking = equipment.get_booking(conn, move["code"])
    terms = _terms_for(conn, p, container=container, booking=booking, kind=kind, window=window)
    price = price_window(
        conn, container=container, booking=booking, kind=kind, window=window, original=terms
    )
    goodwill = waivers.waived_cents_for_period(conn, pid)
    claims = list(
        conn.execute("SELECT status,waiver_cents FROM disputes WHERE period_id=?", (pid,))
    )
    waived = goodwill + sum(r[1] for r in claims if r[0] == "upheld")
    before = max(0, p["amount_cents"] - waived)
    after = max(0, price.amount_cents - waived)
    status = "closed" if after else ("waived" if price.amount_cents else "no_charge")
    bill = conn.execute(
        """SELECT v.* FROM invoice_lines l JOIN invoices v ON v.id=l.invoice_id
        WHERE l.period_id=?""",
        (pid,),
    ).fetchone()
    result: dict[str, Any] = {
        "clock": kind.value,
        "period": pid,
        "days": price.billable_days,
        "previous": format_cents(before),
        "amount": format_cents(after),
        "waiver_kept": format_cents(waived),
        "disputes_kept": [r[0] for r in claims],
    }
    if bill:
        status = "invoiced"
        result.update(_adjust(conn, bill, after - before, day, actor, reason, pid))
    periods.remember_period(conn, pid)
    conn.execute(
        """UPDATE charge_periods SET customer_tariff_id=?,free_days=?,start_on=?,end_on=?,
        elapsed_days=?,billable_days=?,amount_cents=?,status=?,computed_at=? WHERE id=?""",
        (
            price.customer_tariff_id,
            price.free_days,
            window.start_on.isoformat(),
            window.end_on.isoformat(),
            price.elapsed_days,
            price.billable_days,
            price.amount_cents,
            status,
            utc_now(),
            pid,
        ),
    )
    remember_terms(conn, pid, price)
    return {**result, "status": status}


def _terms_for(
    conn: sqlite3.Connection,
    p: dict[str, Any],
    *,
    container: dict[str, Any],
    booking: dict[str, Any],
    kind: ChargeKind,
    window: ClockWindow,
) -> dict[str, Any]:
    """The terms the corrected clock is priced on: those of the day it really started.

    A clock whose first day didn't move keeps the terms it was priced on, and so does
    one that moved without crossing a change of price. Across a change it takes the
    terms of the real day, with the free days the booking had already been granted.
    """
    started = date.fromisoformat(p["start_on"])
    if window.start_on == started:
        return p

    def on(day: date) -> dict[str, Any]:
        carrier, own = resolve_tariffs(
            conn, container=container, booking=booking, kind=kind, on=day
        )
        return {**(own or carrier), "customer_tariff_id": None if own is None else own["id"]}

    def same(one: dict[str, Any], other: dict[str, Any]) -> bool:
        keys = ("customer_tariff_id", "day_basis", "tiers_json")
        return all(one[key] == other[key] for key in keys)

    before, real = on(started), on(window.start_on)
    if same(before, real) and before["free_days"] == real["free_days"]:
        return p
    granted = (
        int(p["free_days"]) - int(before["free_days"])
        if same(p, before)
        else equipment.free_days_adjustment(
            conn, booking_id=int(booking["id"]), charge_kind=kind.value
        )
    )
    return {**p, **real, "free_days": max(0, int(real["free_days"]) + granted)}


def _adjust(
    conn: sqlite3.Connection,
    bill: sqlite3.Row,
    change: int,
    day: str,
    actor: str,
    reason: str,
    pid: int,
) -> dict[str, Any]:
    # Round on the whole original bill, including earlier corrections to either clock.
    prior = conn.execute(
        "SELECT coalesce(sum(subtotal_change),0) FROM bill_changes WHERE invoice_id=?",
        (bill["id"],),
    ).fetchone()[0]
    subtotal = bill["subtotal_cents"] + prior

    def totals(base: int) -> tuple[int, int]:
        net = base - apply_basis_points(base, bill["discount_bp"])
        return net, apply_basis_points(net, bill["vat_bp"])

    old_net, old_tax = totals(subtotal)
    new_net, new_tax = totals(subtotal + change)
    tax = new_tax - old_tax
    delta = new_net - old_net + tax
    result: dict[str, Any] = {
        "invoice": bill["number"],
        "difference": format_cents(delta),
        "vat": format_cents(tax),
        "on": day,
    }
    if change == 0:
        return result
    conn.execute(
        """INSERT INTO bill_changes(invoice_id,period_id,subtotal_change,changed_on)
                   VALUES(?,?,?,?)""",
        (bill["id"], pid, change, day),
    )
    if delta > 0:
        number = next_invoice_number(conn, day)
        due = date.fromisoformat(day) + (
            date.fromisoformat(bill["due_on"]) - date.fromisoformat(bill["issued_on"])
        )
        iid = billing.create_invoice(
            conn,
            number=number,
            customer_id=bill["customer_id"],
            issued_on=day,
            due_on=due.isoformat(),
            subtotal_cents=change,
            discount_cents=change - (new_net - old_net),
            vat_cents=tax,
            total_cents=delta,
        )
        conn.execute(
            """UPDATE invoices SET terms_days=?,correction_period=?,corrects=?,
                vat_bp=?,discount_bp=?,vat_number=?
                     WHERE id=?""",
            (
                bill["terms_days"],
                pid,
                bill["id"],
                bill["vat_bp"],
                bill["discount_bp"],
                bill["vat_number"],
                iid,
            ),
        )
        billing.insert_line(
            conn,
            invoice_id=iid,
            period_id=None,
            source_invoice_id=bill["id"],
            description=f"Correction to {bill['number']} period #{pid}",
            quantity_days=1,
            unit_cents=change,
            amount_cents=change,
        )
        result["supplement"] = number
        audit.record(
            conn,
            actor=actor,
            action="invoice.supplement",
            entity="invoice",
            entity_id=iid,
            detail={**result, "reason": reason},
        )
    elif delta < 0:
        result.update(_credit(conn, pid, bill, -delta, -tax, day, actor, reason))
    return result


def _credit(
    conn: sqlite3.Connection,
    pid: int,
    bill: sqlite3.Row,
    amount: int,
    tax: int,
    day: str,
    actor: str,
    reason: str,
) -> dict[str, Any]:
    released = 0
    notes = []
    for target in conn.execute(
        """SELECT * FROM invoices WHERE id=? OR (corrects=? AND correction_period=?)
        ORDER BY id DESC""",
        (bill["id"], bill["id"], pid),
    ):
        iid = target["id"]
        available = (
            target["total_cents"]
            - receipts.credited_cents(conn, iid)
            - receipts.written_off_cents(conn, iid)
        )
        part = min(amount, available)
        if part <= 0:
            continue
        excess = max(0, receipts.settled_cents(conn, iid) + part - target["total_cents"])
        for allocation in conn.execute(
            """SELECT * FROM payment_allocations WHERE invoice_id=?
                AND payment_id NOT IN (SELECT payment_id FROM payment_reversals)
                ORDER BY id DESC""",
            (iid,),
        ).fetchall():
            if not excess:
                break
            free = min(excess, allocation["amount_cents"])
            receipts.release(conn, allocation["id"], free)
            released += free
            excess -= free
        note = receipts.insert_credit_note(
            conn, invoice_id=iid, issued_on=day, amount_cents=part, reason=reason, created_by=actor
        )
        share = tax if part == amount else min(tax, target["vat_cents"])
        conn.execute("UPDATE credit_notes SET correction_vat=? WHERE id=?", (share, note))
        refresh_invoice_status(conn, iid)
        notes.append({"invoice": target["number"], "credit": format_cents(part), "note": note})
        audit.record(
            conn,
            actor=actor,
            action="invoice.correction_credit",
            entity="invoice",
            entity_id=iid,
            detail={**notes[-1], "reason": reason},
        )
        amount -= part
        tax -= share
        if not amount:
            break
    if amount:
        steps = " ".join(
            adjustment_steps(conn, row["id"], row["number"], day)
            for row in conn.execute(
                "SELECT id,number FROM invoices WHERE id=? OR (corrects=? AND correction_period=?)",
                (bill["id"], bill["id"], pid),
            )
        )
        raise DemurlyError(
            ErrorCode.INVOICE_STATE,
            f"{bill['number']} has insufficient credit room. {steps} "
            "Retry move correct after checking the adjustments.",
        )
    return {"credits": notes, "released": format_cents(released)}


def standing_adjustments(conn: sqlite3.Connection, iid: int) -> list[dict[str, Any]]:
    """Credit notes and write-offs an invoice still carries, newest first."""
    return [
        dict(row)
        for row in conn.execute(
            """SELECT 'credit' AS kind,id,amount_cents,reason FROM credit_notes
            WHERE invoice_id=? AND reversed_on IS NULL AND correction_vat IS NULL
            UNION ALL SELECT 'write-off',id,amount_cents,reason FROM write_offs
            WHERE invoice_id=? AND reversed_on IS NULL ORDER BY id DESC""",
            (iid, iid),
        )
    ]


def adjustment_steps(conn: sqlite3.Connection, iid: int, number: str, day: str) -> str:
    steps = []
    for row in standing_adjustments(conn, iid):
        steps.append(
            f"{row['kind']} #{row['id']} for {format_cents(row['amount_cents'])}. "
            f"If incorrect use invoice reverse-{row['kind']} --number {number} "
            f"--reversed-on {day} --reason REASON --actor REVIEWER."
        )
    return " ".join(steps)
