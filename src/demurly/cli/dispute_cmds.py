"""Commands for disputes: opening one, deciding it, listing what waits."""

from __future__ import annotations

from datetime import timedelta

import click

from demurly.cli.main import Runtime
from demurly.cli.options import actor_option, customer_option
from demurly.cli.render import emit, table
from demurly.domain import reporting
from demurly.domain.disputes import decide_dispute, extend_deadline, open_dispute
from demurly.specs.enums import DisputeStatus
from demurly.store import disputes as disputes_store


def register(group: click.Group) -> None:
    """Attach the dispute commands to the root group."""
    group.add_command(dispute_group)


@click.group("dispute")
def dispute_group() -> None:
    """Customer disputes against charge periods."""


@dispute_group.command("open")
@click.option("--period", "period_id", required=True, type=int)
@click.option("--opened", "opened_on", required=True)
@click.option("--reason", required=True)
@click.option(
    "--respond-by", "respond_by", default=None, help="The day the desk promised a decision."
)
@click.option("--actor", required=True)
@click.pass_obj
def dispute_open(
    runtime: Runtime,
    period_id: int,
    opened_on: str,
    reason: str,
    respond_by: str | None,
    actor: str,
) -> None:
    """Open a dispute and freeze the period."""
    dispute = open_dispute(
        runtime.open(),
        actor=actor,
        period_id=period_id,
        opened_on=opened_on,
        reason=reason,
        respond_by=respond_by,
    )
    emit(
        dispute,
        as_json=runtime.as_json,
        text=table([dispute], ["id", "period_id", "status", "reason"]),
    )


@dispute_group.command("decide")
@click.option("--id", "dispute_id", required=True, type=int)
@click.option("--decision", required=True, type=click.Choice(["upheld", "rejected", "withdrawn"]))
@click.option("--decided", "decided_on", required=True)
@click.option("--waiver", default="0.00")
@click.option("--note", default="")
@click.option("--actor", required=True)
@click.pass_obj
def dispute_decide(
    runtime: Runtime,
    dispute_id: int,
    decision: str,
    decided_on: str,
    waiver: str,
    note: str,
    actor: str,
) -> None:
    """Decide a dispute; the decider must differ from the opener."""
    dispute = decide_dispute(
        runtime.open(),
        actor=actor,
        dispute_id=dispute_id,
        decision=DisputeStatus.parse(decision, field="decision"),
        decided_on=decided_on,
        waiver=waiver,
        note=note,
    )
    emit(
        dispute,
        as_json=runtime.as_json,
        text=table([dispute], ["id", "status", "waiver_cents", "decided_on", "decided_by"]),
    )


@dispute_group.command("extend")
@click.option("--id", "dispute_id", required=True, type=int)
@click.option("--to", "respond_by", required=True, help="The new promised decision date.")
@click.option("--note", default="", help="Why the carrier was given more time.")
@click.option("--actor", required=True)
@click.pass_obj
def dispute_extend(
    runtime: Runtime, dispute_id: int, respond_by: str, note: str, actor: str
) -> None:
    """Move a promised decision date later, never earlier."""
    dispute = extend_deadline(
        runtime.open(), actor=actor, dispute_id=dispute_id, respond_by=respond_by, note=note
    )
    emit(
        dispute,
        as_json=runtime.as_json,
        text=table([dispute], ["id", "status", "opened_on", "respond_by"]),
    )


def _opened_on_or_before(min_days: int) -> str | None:
    """The cut-off date for a dispute that has waited at least ``min_days``."""
    if min_days <= 0:
        return None
    return (reporting.today() - timedelta(days=min_days)).isoformat()


@dispute_group.command("reopen")
@click.option("--id", "dispute_id", required=True, type=int, help="The withdrawn dispute.")
@click.option("--reason", required=True, help="What came back to support the charge.")
@click.option("--on", "reopened_on", default=None, help="The day it came back.")
@actor_option
@click.pass_obj
def dispute_reopen(
    runtime: Runtime, dispute_id: int, reason: str, reopened_on: str | None, actor: str
) -> None:
    """Put a withdrawn dispute back in the queue."""
    from demurly.domain.disputes import reopen_dispute

    dispute = reopen_dispute(
        runtime.open(),
        actor=actor,
        dispute_id=dispute_id,
        reason=reason,
        reopened_on=reopened_on or reporting.today().isoformat(),
    )
    text = f"dispute\t{dispute['id']}\nstatus\t{dispute['status']}\nreason\t{reason}"
    emit(dispute, as_json=runtime.as_json, text=text)


@dispute_group.command("list")
@click.option("--status", default=None, type=click.Choice([item.value for item in DisputeStatus]))
@customer_option
@click.option(
    "--min-days",
    "min_days",
    default=0,
    show_default=True,
    help="Only disputes opened that long ago.",
)
@click.pass_obj
def dispute_list(
    runtime: Runtime, status: str | None, customer_code: str | None, min_days: int
) -> None:
    """List disputes, newest first."""
    rows = disputes_store.list_disputes(
        runtime.open().connection,
        status=None if status is None else DisputeStatus.parse(status, field="status"),
        customer_code=customer_code,
        opened_on_or_before=_opened_on_or_before(min_days),
    )
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(
            rows,
            [
                "id",
                "container_number",
                "customer_code",
                "charge_kind",
                "opened_on",
                "status",
                "waiver_cents",
            ],
        ),
    )
