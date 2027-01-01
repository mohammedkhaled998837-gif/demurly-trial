"""CSV out for the accounting side: statements, the month-end pack and the VAT file.

These three go to an accountant or a model, so they live apart from the invoice
register and the credit desk's working files.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from demurly.domain.csv_rows import writer as csv_writer
from demurly.store.db import Database

VAT_COLUMNS = (
    "kind",
    "number",
    "customer",
    "vat_number",
    "issued_on",
    "net",
    "vat",
    "total",
)

STATEMENT_COLUMNS = (
    "number",
    "issued_on",
    "due_on",
    "net",
    "vat",
    "total",
    "paid",
    "outstanding",
    "days_late",
)

PACK_COLUMNS = ("section", "line", "value")


def export_statement(
    db: Database,
    *,
    path: Path,
    customer_code: str,
    as_of: str,
    start_on: str | None = None,
    end_on: str | None = None,
) -> dict[str, Any]:
    """Write one customer's statement as a CSV an accountant can reconcile."""
    from demurly.domain.statement import statement

    payload = statement(
        db, customer_code=customer_code, as_of=as_of, start_on=start_on, end_on=end_on
    )
    # A window can have activity against a bill issued months earlier.
    issued = {r["number"] for r in payload["invoices"]}
    events = (
        [r for r in payload["movements"] if r["event"] != "invoice" or r["invoice"] not in issued]
        if payload["window"]
        else []
    )
    columns = (
        (*STATEMENT_COLUMNS, "event", "event_on", "movement", "movement_vat")
        if payload["window"]
        else STATEMENT_COLUMNS
    )
    with csv_writer(path, columns) as writer:
        for row in payload["invoices"]:
            writer.writerow({column: row[column] for column in STATEMENT_COLUMNS})
        for event in events:
            writer.writerow(
                {
                    "number": event["invoice"],
                    "event": event["event"],
                    "event_on": event["day"],
                    "movement": event["amount"],
                    "movement_vat": event["vat"],
                }
            )
    return {
        "path": str(path),
        "customer": payload["customer_code"],
        "as_of": payload["as_of"],
        "rows": len(payload["invoices"]) + len(events),
        "outstanding_cents": payload["outstanding_cents"],
        "credit_cents": payload["credit_cents"],
        "held_account": payload["held_account"],
        "hold_since": payload["hold_since"],
        "hold_reason": payload["hold_reason"],
    }


def export_pack(db: Database, *, path: Path, month: str, compare: bool = False) -> dict[str, Any]:
    """Write the month-end pack as a flat CSV an accountant can paste into a model."""
    from demurly.domain.monthly_pack import monthly_pack

    payload = monthly_pack(db, month=month, compare=compare)
    lines: list[dict[str, str]] = []

    def add(section: str, line: str, value: Any) -> None:
        lines.append({"section": section, "line": line, "value": str(value)})

    add("month", "month", payload["month"])
    for event in payload["movements"]:
        label = f"{event['day']} {event['customer']} {event['event']} {event['invoice'] or ''}"
        add("movements", label.rstrip(), event["amount"])
    add("month", "window_start", payload["window"][0])
    add("month", "window_end", payload["window"][1])
    for row in payload["periods"]:
        add("periods", f"{row['charge_kind']} periods", row["periods"])
        add("periods", f"{row['charge_kind']} billable_days", row["billable_days"])
        add("periods", f"{row['charge_kind']} amount", row["amount"])
    add("invoices", "count", payload["invoices"]["count"])
    add("invoices", "total", payload["invoices"]["total"])
    add("disputes", "count", payload["disputes"]["count"])
    add("disputes", "waived", payload["disputes"]["waived"])
    add("held", "disputes", payload["held"]["disputes"])
    add("held", "amount", payload["held"]["amount"])
    add("dso", "dso_days", payload["dso"]["dso_days"])
    add("dso", "outstanding", payload["dso"]["outstanding"])
    add("provision", "provision", payload["provision"]["provision"])
    add("provision", "balance", payload["provision"]["balance"])
    add("promises", "standing", payload["promises"]["standing"])
    add("credit", "accounts", payload["credit"]["accounts"])
    add("credit", "holds", payload["credit"]["holds"])
    add("credit", "watches", payload["credit"]["watches"])
    add("credit", "late", payload["credit"]["late"])
    add("credit", "stopped", payload["credit"]["stopped"])
    for row in payload["segments"]:
        add("segments", f"{row['segment']} accounts", row["accounts"])
        add("segments", f"{row['segment']} outstanding", row["outstanding"])
        add("segments", f"{row['segment']} late_60", row["late_60"])
        add("segments", f"{row['segment']} dso_days", row["dso_days"])
        add("segments", f"{row['segment']} stopped", row["stopped"])
    add("promises", "promised", payload["promises"]["promised"])
    add("overdue", "invoices", payload["overdue"]["invoices"])
    add("overdue", "outstanding", payload["overdue"]["outstanding"])
    add("vat", "vat_output", payload["vat_output"])
    if compare:
        add("compare", "previous_month", payload["previous_month"])
        for key, value in payload["change"].items():
            add("compare", key, value)
    with csv_writer(path, PACK_COLUMNS) as writer:
        for row in lines:
            writer.writerow({column: row[column] for column in PACK_COLUMNS})
    return {
        "path": str(path),
        "month": payload["month"],
        "rows": len(lines),
        "invoiced": payload["invoices"]["total"],
        "overdue": payload["overdue"]["outstanding"],
        "credit_holds": payload["credit"]["holds"],
        "segments": len(payload["segments"]),
    }


def export_vat(db: Database, *, path: Path, start_on: str, end_on: str) -> dict[str, Any]:
    """Write the output-VAT return for a window as the CSV an accountant files from."""
    from demurly.domain.vat import vat_return

    payload = vat_return(db, start_on=start_on, end_on=end_on)
    written = 0
    with csv_writer(path, VAT_COLUMNS) as writer:
        for invoice in [*payload["invoices"], *payload["credit_notes"]]:
            writer.writerow({column: invoice[column] for column in VAT_COLUMNS})
            written += 1
    return {
        "path": str(path),
        "rows": written,
        "total_vat": payload["total_vat"],
        "window": payload["window"],
    }
