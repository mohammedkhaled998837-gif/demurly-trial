"""The desk control checks: records that disagree with each other.

Each of these names a row that another row contradicts, such as a bill outside a
limit or two bills against one clock. The money reports live in
`desk_money_report_cmds.py`; both are attached to the report group at import time.
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import as_of_option, customer_option
from demurly.cli.render import emit, filters, table
from demurly.domain import reporting


@click.command("limit-breaches")
@customer_option
@click.pass_obj
def report_limit_breaches(runtime: Runtime, customer_code: str | None) -> None:
    """Invoices that took an account past the limit it was given."""
    from demurly.domain.limit_breaches import limit_breaches

    payload = limit_breaches(runtime.open())
    if customer_code:
        wanted = customer_code.strip().upper()
        payload["breaches"] = [
            entry for entry in payload["breaches"] if str(entry["customer"]).upper() == wanted
        ]
        payload["customers"] = [
            entry for entry in payload["customers"] if str(entry["customer"]).upper() == wanted
        ]
    text = table(
        payload["breaches"],
        ["customer", "invoice", "issued_on", "limit", "balance", "over", "over_share"],
    )
    text += "\n" + table(payload["customers"], ["customer", "breaches", "worst_over"])
    text += f"\nbreaches\t{payload['count']}\tworst over {payload['worst_over']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("hold-billing")
@click.pass_obj
def report_hold_billing(runtime: Runtime) -> None:
    """Invoices raised against an account that was on stop."""
    from demurly.domain.hold_billing import hold_billing

    payload = hold_billing(runtime.open())
    text = table(
        payload["breaches"],
        ["invoice", "customer", "issued_on", "amount", "held_from", "held_to", "hold_reason"],
    )
    text += "\n" + table(payload["by_customer"], ["customer", "invoices", "amount"])
    text += f"\nraised on hold\t{payload['count']}\tamount {payload['amount']}"
    text += f"\nstill held\t{payload['still_held']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("late-claims")
@click.option("--by-month", "by_month", is_flag=True, help="Read the late claims month by month.")
@click.pass_obj
def report_late_claims(runtime: Runtime, by_month: bool) -> None:
    """Disputes opened after the claim window had closed."""
    from demurly.domain.dispute_windows import late_claims

    payload = late_claims(runtime.open())
    text = table(
        payload["claims"],
        [
            "dispute",
            "customer",
            "container",
            "period_end",
            "opened_on",
            "window_days",
            "days_past_window",
            "amount",
        ],
    )
    if by_month:
        text += "\n" + table(payload["by_month"], ["month", "claims", "amount"])
    else:
        text += "\n" + table(payload["by_customer"], ["customer", "disputes", "amount"])
    text += f"\nlate claims\t{payload['count']}\tamount {payload['amount']}"
    text += f"\nworst\t{payload['worst_days']} days past the window"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("plan-shortfall")
@click.pass_obj
def report_plan_shortfall(runtime: Runtime) -> None:
    """Agreed plans whose parts do not cover the invoice they were made for."""
    from demurly.domain.plan_shortfall import plan_shortfall

    payload = plan_shortfall(runtime.open())
    text = table(
        payload["plans"],
        [
            "plan",
            "customer",
            "invoice",
            "created_on",
            "parts",
            "invoice_amount",
            "parts_amount",
            "gap",
        ],
    )
    text += "\n" + table(payload["by_customer"], ["customer", "plans", "gap"])
    text += f"\nplans short\t{payload['count']}\tgap {payload['gap']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("duplicate-promises")
@click.pass_obj
def report_duplicate_promises(runtime: Runtime) -> None:
    """Invoices carrying more than one promise that is still standing."""
    from demurly.domain.duplicate_promises import duplicate_promises

    payload = duplicate_promises(runtime.open())
    text = table(
        payload["invoices"], ["invoice", "customer", "invoice_amount", "promised_amount", "over"]
    )
    text += "\n" + table(payload["by_customer"], ["customer", "invoices"])
    text += f"\ninvoices\t{payload['count']}\tpromises {payload['promises']}"
    text += f"\nover the bill\t{payload['over']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("write-off-recovery")
@click.pass_obj
def report_write_off_recovery(runtime: Runtime) -> None:
    """Money that landed on a bill the desk had already given up."""
    from demurly.domain.written_off_relief import relief_after_write_off

    payload = relief_after_write_off(runtime.open())
    text = table(
        payload["recoveries"],
        [
            "invoice",
            "customer",
            "written_on",
            "written",
            "credited_after",
            "paid_after",
            "recovered",
        ],
    )
    text += "\n" + table(payload["by_customer"], ["customer", "invoices", "recovered"])
    text += f"\nrecoveries\t{payload['count']}\trecovered {payload['recovered']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("terms-mismatch")
@click.pass_obj
def report_terms_mismatch(runtime: Runtime) -> None:
    """Invoices whose due day does not match the terms on the account."""
    from demurly.domain.terms_mismatch import terms_mismatch

    payload = terms_mismatch(runtime.open())
    text = table(
        payload["invoices"],
        ["invoice", "customer", "issued_on", "due_on", "expected_due_on", "gap_days", "amount"],
    )
    text += "\n" + table(payload["by_customer"], ["customer", "invoices", "amount"])
    text += f"\ninvoices\t{payload['count']}\tearlier {payload['earlier']} later {payload['later']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("promise-coverage")
@as_of_option
@click.option(
    "--days", default=7, show_default=True, type=int, help="How far ahead to look for dates."
)
@click.pass_obj
def report_promise_coverage(runtime: Runtime, as_of: str | None, days: int) -> None:
    """Promises coming due with no chase booked against them."""
    from demurly.domain.promise_coverage import uncovered_promises

    payload = uncovered_promises(
        runtime.open(), as_of=as_of or reporting.today().isoformat(), days=days
    )
    text = table(
        payload["promises"],
        ["promise", "invoice", "customer", "promised_on", "days_left", "last_chased_on", "amount"],
    )
    text += "\n" + table(payload["by_customer"], ["customer", "promises", "amount"])
    text += f"\nuncovered\t{payload['count']}\tamount {payload['amount']}"
    text += f"\nnever chased\t{payload['never_chased']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("promise-band-mix")
@click.pass_obj
def report_promise_band_mix(runtime: Runtime) -> None:
    """Broken promises by how long the customer had asked for."""
    from demurly.domain.promise_band_mix import broken_band_mix

    payload = broken_band_mix(runtime.open())
    text = table(payload["bands"], ["band", "promises", "amount"])
    text += "\n" + table(payload["by_month"], ["month", "promises", "amount"])
    text += f"\nbroken\t{payload['count']}\tamount {payload['amount']}"
    text += f"\nlongest asked\t{payload['longest_days']} days"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("limit-headroom")
@click.pass_obj
def report_limit_headroom(runtime: Runtime) -> None:
    """Accounts sorted by how little room is left under their limit."""
    from demurly.domain.limit_headroom import limit_headroom

    payload = limit_headroom(runtime.open())
    text = table(
        payload["accounts"],
        ["customer", "limit", "outstanding", "headroom", "used_share", "over_limit"],
    )
    text += f"\naccounts\t{payload['count']}\ttight {payload['tight']}"
    text += f"\nheadroom\t{payload['headroom']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("audit-entity-mix")
@click.pass_obj
def report_audit_entity_mix(runtime: Runtime) -> None:
    """Where the changes land, read from the audit trail."""
    from demurly.domain.audit_entity_mix import audit_entity_mix

    payload = audit_entity_mix(runtime.open())
    text = table(payload["entities"], ["entity", "rows", "share", "actors", "last_at"])
    text += f"\nentities\t{payload['count']}\trows {payload['rows']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("line-count-mix")
@click.pass_obj
def report_line_count_mix(runtime: Runtime) -> None:
    """How many lines a bill carries, and where the money sits."""
    from demurly.domain.line_count_mix import line_count_mix

    payload = line_count_mix(runtime.open())
    text = table(payload["bands"], ["band", "invoices", "amount", "share"])
    text += f"\ninvoices\t{payload['invoices']}\tamount {payload['amount']}"
    text += f"\tempty {payload['empty_bills']}\taverage lines {payload['average_lines']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("audit-action-mix")
@click.pass_obj
def report_audit_action_mix(runtime: Runtime) -> None:
    """Which actions fill the audit trail."""
    from demurly.domain.audit_action_mix import audit_action_mix

    payload = audit_action_mix(runtime.open())
    text = table(payload["actions"], ["action", "rows", "share", "actors", "last_at"])
    text += f"\nactions\t{payload['count']}\trows {payload['rows']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("audit-activity")
@click.option("--months", "months", default=6, show_default=True, help="How many months back.")
@click.pass_obj
def report_audit_activity(runtime: Runtime, months: int) -> None:
    """What each person did, month by month, from the audit trail."""
    from demurly.domain.audit_activity import audit_activity

    payload = audit_activity(runtime.open(), months=max(months, 1))
    text = table(payload["rows"], ["month", "actor", "actions"])
    text += f"\nmonths\t{len(payload['months'])}\tactions {payload['actions']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("far-out-promises")
@as_of_option
@click.option("--days", default=90, show_default=True, type=int, help="How far out counts as far.")
@click.pass_obj
def report_far_out_promises(runtime: Runtime, as_of: str | None, days: int) -> None:
    """Standing promises dated further out than the desk's patience."""
    from demurly.domain.far_out_promises import far_out_promises

    payload = far_out_promises(
        runtime.open(), as_of=as_of or reporting.today().isoformat(), days=days
    )
    text = table(
        payload["promises"],
        ["promise", "invoice", "customer", "issued_on", "promised_on", "days_ahead", "amount"],
    )
    text += "\n" + table(payload["by_customer"], ["customer", "promises", "amount"])
    text += f"\npromises\t{payload['count']}\tamount {payload['amount']}"
    text += f"\nfurthest\t{payload['furthest_days']} days ahead"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("invoice-size-mix")
@click.pass_obj
def report_invoice_size_mix(runtime: Runtime) -> None:
    """The book counted in bands by the size of its bills."""
    from demurly.domain.invoice_size_mix import invoice_size_mix

    payload = invoice_size_mix(runtime.open())
    text = table(
        payload["bands"],
        ["band", "invoices", "amount", "share", "average"],
    )
    text += f"\ninvoices\t{payload['invoices']}\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("invoice-outliers")
@click.option(
    "--factor",
    "factor",
    default=3.0,
    show_default=True,
    type=float,
    help="How many times the median counts as an outlier.",
)
@click.pass_obj
def report_invoice_outliers(runtime: Runtime, factor: float) -> None:
    """Invoices far above what the book usually bills."""
    from demurly.domain.invoice_outliers import invoice_outliers

    payload = invoice_outliers(runtime.open(), factor=factor)
    text = table(
        payload["invoices"],
        ["invoice", "customer", "issued_on", "amount", "times_median", "over_limit"],
    )
    text += f"\nmedian\t{payload['median']}"
    text += f"\noutliers\t{payload['count']}\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


COMMANDS: tuple[click.Command, ...] = (
    report_audit_action_mix,
    report_limit_breaches,
    report_hold_billing,
    report_late_claims,
    report_plan_shortfall,
    report_duplicate_promises,
    report_write_off_recovery,
    report_terms_mismatch,
    report_promise_coverage,
    report_promise_band_mix,
    report_limit_headroom,
    report_audit_entity_mix,
    report_line_count_mix,
    report_audit_activity,
    report_far_out_promises,
    report_invoice_size_mix,
    report_invoice_outliers,
)
