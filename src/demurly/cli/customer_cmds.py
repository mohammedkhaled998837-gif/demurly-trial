"""Commands for the customer book: who pays, on what terms."""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import actor_option
from demurly.cli.render import emit, table
from demurly.domain.money import parse_cents
from demurly.domain.registry import register_customer, update_customer_terms
from demurly.store import organisation


def _basis_points(raw: str) -> int:
    """Read a percentage a clerk typed (14) as basis points (1400)."""
    from demurly.domain.money import parse_basis_points

    return parse_basis_points(raw, field="rate")


def register(group: click.Group) -> None:
    """Attach the customer commands to the root group."""
    group.add_command(customer_group)


@click.group("customer")
def customer_group() -> None:
    """The parties that pay demurrage and detention."""


@customer_group.command("add")
@click.option("--code", required=True)
@click.option("--name", required=True)
@click.option("--email", "billing_email", default=None)
@click.option("--terms", "payment_terms_days", default=30, type=int)
@click.option("--discount-bp", "discount_bp", default=0, type=int)
@click.option("--credit-limit", "credit_limit", default="0.00")
@click.option(
    "--vat-rate",
    "vat_rate",
    default="0",
    help="VAT rate as a percentage, e.g. 14.",
)
@click.option(
    "--vat-number",
    "vat_number",
    default="",
    help="The customer's tax registration number.",
)
@click.option(
    "--interest-rate",
    "interest_rate",
    default="0",
    help="Annual rate charged on overdue invoices, as a percentage.",
)
@click.option(
    "--interest-grace-days",
    "interest_grace_days",
    default=0,
    type=int,
    help="Days after the due date before interest starts; 0 means at once.",
)
@click.option(
    "--claim-window",
    "claim_window",
    default=0,
    type=int,
    help="Days the contract allows to raise a charge; 0 means no window.",
)
@click.option("--segment", "segment", default="", help="The group the desk reports on, e.g. NVOCC.")
@click.option("--actor", required=True)
@click.pass_obj
def customer_add(
    runtime: Runtime,
    code: str,
    name: str,
    billing_email: str | None,
    payment_terms_days: int,
    discount_bp: int,
    credit_limit: str,
    vat_rate: str,
    vat_number: str,
    interest_rate: str,
    interest_grace_days: int,
    claim_window: int,
    segment: str,
    actor: str,
) -> None:
    """Register a customer."""
    record = register_customer(
        runtime.open(),
        actor=actor,
        code=code,
        name=name,
        billing_email=billing_email,
        payment_terms_days=payment_terms_days,
        discount_bp=discount_bp,
        credit_limit_cents=parse_cents(credit_limit, field="credit_limit"),
        claim_window_days=claim_window,
        vat_bp=_basis_points(vat_rate or "0"),
        vat_number=vat_number,
        interest_bp=_basis_points(interest_rate or "0"),
        interest_grace_days=interest_grace_days,
        segment=segment,
    )
    emit(
        record,
        as_json=runtime.as_json,
        text=table(
            [record],
            [
                "code",
                "name",
                "segment",
                "payment_terms_days",
                "discount_bp",
                "credit_limit_cents",
            ],
        ),
    )


@customer_group.command("update")
@click.option("--code", required=True)
@click.option("--name", default=None)
@click.option("--email", "billing_email", default=None)
@click.option("--terms", "payment_terms_days", default=None, type=int)
@click.option("--discount-bp", "discount_bp", default=None, type=int)
@click.option("--credit-limit", "credit_limit", default=None)
@click.option("--claim-window", "claim_window", default=None, type=int)
@click.option("--vat-rate", "vat_rate", default=None, help="VAT rate as a percentage, e.g. 14.")
@click.option("--vat-number", "vat_number", default=None)
@click.option("--interest-rate", "interest_rate", default=None)
@click.option("--interest-grace-days", "interest_grace_days", default=None, type=int)
@click.option("--segment", "segment", default=None, help="The group the desk reports on.")
@click.option("--active", "active", flag_value=True, default=None)
@click.option("--inactive", "active", flag_value=False)
@click.option("--actor", required=True)
@click.pass_obj
def customer_update(
    runtime: Runtime,
    code: str,
    name: str | None,
    billing_email: str | None,
    payment_terms_days: int | None,
    discount_bp: int | None,
    credit_limit: str | None,
    claim_window: int | None,
    vat_rate: str | None,
    vat_number: str | None,
    interest_rate: str | None,
    interest_grace_days: int | None,
    segment: str | None,
    active: bool | None,
    actor: str,
) -> None:
    """Change a customer's commercial terms."""
    record = update_customer_terms(
        runtime.open(),
        actor=actor,
        code=code,
        name=name,
        billing_email=billing_email,
        payment_terms_days=payment_terms_days,
        discount_bp=discount_bp,
        credit_limit_cents=None
        if credit_limit is None
        else parse_cents(credit_limit, field="credit_limit"),
        claim_window_days=claim_window,
        vat_bp=None if vat_rate is None else _basis_points(vat_rate),
        vat_number=vat_number,
        interest_bp=None if interest_rate is None else _basis_points(interest_rate),
        interest_grace_days=interest_grace_days,
        segment=segment,
        active=active,
    )
    emit(
        record,
        as_json=runtime.as_json,
        text=table(
            [record],
            [
                "code",
                "name",
                "payment_terms_days",
                "discount_bp",
                "credit_limit_cents",
                "claim_window_days",
                "vat_bp",
                "vat_number",
                "interest_bp",
                "interest_grace_days",
                "segment",
                "active",
            ],
        ),
    )


@customer_group.command("credit-check")
@click.option("--code", "customer_code", required=True)
@click.option("--amount", required=True, help="The next piece of business to test.")
@click.pass_obj
def customer_credit_check(runtime: Runtime, customer_code: str, amount: str) -> None:
    """Say whether an amount fits under the customer's credit limit."""
    from demurly.domain.credit_reporting import credit_check

    verdict = credit_check(runtime.open(), customer_code=customer_code, amount=amount)
    text = "\n".join(f"{key}\t{value}" for key, value in verdict.items() if value is not None)
    emit(verdict, as_json=runtime.as_json, text=text)
    if verdict["verdict"] == "over_limit":
        raise SystemExit(1)


@customer_group.command("retire")
@click.option("--code", required=True, help="The customer to take off the book.")
@click.option("--reason", required=True, help="Why the account is being closed.")
@actor_option
@click.pass_obj
def customer_retire(runtime: Runtime, code: str, reason: str, actor: str) -> None:
    """Take a customer off the book, once nothing of theirs is open."""
    from demurly.domain.registry import retire_customer

    retired = retire_customer(runtime.open(), actor=actor, code=code, reason=reason)
    text = f"customer\t{retired['customer']}\nactive\tno\nreason\t{retired['reason']}"
    emit(retired, as_json=runtime.as_json, text=text)


@customer_group.command("limit")
@click.option("--code", required=True, help="The customer whose limit moves.")
@click.option("--amount", required=True, help="The new limit.")
@click.option("--reason", required=True, help="Why the limit moves.")
@actor_option
@click.pass_obj
def customer_limit(runtime: Runtime, code: str, amount: str, reason: str, actor: str) -> None:
    """Set a credit limit, with the reason it moved written down."""
    from demurly.domain.limit_changes import change_limit

    change = change_limit(
        runtime.open(), actor=actor, customer_code=code, amount=amount, reason=reason
    )
    text = f"customer\t{change['customer']}\n{change['from']} -> {change['to']}"
    text += f"\n{change['direction']}\nreason\t{change['reason']}"
    emit(change, as_json=runtime.as_json, text=text)


@customer_group.command("page")
@click.option("--code", required=True, help="The customer to answer for.")
@click.option("--as-of", "as_of", default=None, help="The day the page answers for.")
@click.pass_obj
def customer_page_command(runtime: Runtime, code: str, as_of: str | None) -> None:
    """One account on one page: what it owes, what it agreed, what is in the drawer."""
    from demurly.domain.customer_page import customer_page
    from demurly.domain.reporting import today

    page = customer_page(runtime.open(), customer_code=code, as_of=as_of or today().isoformat())
    text = f"customer\t{page['customer']}\t{page['name']}"
    text += (
        f"\nsegment\t{page['segment']}\tlimit {page['credit_limit']}\theadroom {page['headroom']}"
    )
    text += f"\noutstanding\t{page['outstanding']}\tlate {page['late']}"
    text += f"\naction\t{page['action']}\toldest {page['oldest_days_late']}d"
    text += f"\npromised\t{page['promised']}\tdisputed {page['disputed']}"
    text += f"\non_plan\t{page['on_plan']}\tplans {page['plans_count']}"
    text += f"\ncheques\t{page['cheques_held']}\toverdue {page['cheques_overdue']}"
    text += f"\nin_drawer\t{page['cheques_value']}\tcredit {page['credit']}"
    text += f"\nrisk\t{page['risk_score']}\t{page['risk_reason']}"
    text += f"\nshortfall\t{page['shortfall']}"
    if page["held_account"]:
        text += f"\nheld\t{page['hold_since']}\t{page['hold_reason']}"
    text += "\n" + table(page["ageing"], ["bucket", "amount"])
    if page["plans"]:
        text += "\n" + table(
            page["plans"], ["plan_id", "invoice", "total", "paid", "next_due", "parts_left"]
        )
    if page["cheques"]:
        text += "\n" + table(page["cheques"], ["reference", "due_on", "amount", "days_left"])
    emit(page, as_json=runtime.as_json, text=text)


@customer_group.command("list")
@click.option("--all", "include_inactive", is_flag=True)
@click.pass_obj
def customer_list(runtime: Runtime, include_inactive: bool) -> None:
    """List customers."""
    rows = organisation.list_customers(runtime.open().connection, active_only=not include_inactive)
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(rows, ["code", "name", "segment", "billing_email", "payment_terms_days"]),
    )
