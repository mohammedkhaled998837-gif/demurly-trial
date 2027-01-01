"""Administrative commands: init, doctor and health.

The commands that move data in and out live in `transfer_cmds`: one module per
family, so neither grows past the size where a reader loses the thread.
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.render import emit, table
from demurly.domain.admin import diagnose, healthcheck, initialise
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.specs.version import __version__


@click.command("init")
@click.pass_obj
def init(runtime: Runtime) -> None:
    """Create a new, empty ledger at --db."""
    if runtime.db_path is None:
        raise DemurlyError(
            ErrorCode.DATABASE_MISSING, "pass --db PATH to name the new ledger", field="db"
        )
    database = initialise(runtime.db_path)
    version = database.schema_version
    database.close()
    emit(
        {"created": str(runtime.db_path), "schema_version": version},
        as_json=runtime.as_json,
        text=f"created\t{runtime.db_path}\nschema\t{version}",
    )


@click.command("health")
@click.pass_obj
def health(runtime: Runtime) -> None:
    """Answer a supervisor's healthcheck with an exit code and a short payload."""
    payload = healthcheck(runtime.open())
    emit(
        payload,
        as_json=runtime.as_json,
        text="\n".join(f"{key}\t{value}" for key, value in payload["checks"].items()),
    )
    if payload["status"] != "ok":
        raise SystemExit(1)


@click.command("doctor")
@click.option(
    "--codes", is_flag=True, help="List the refusal catalogue instead of checking the ledger."
)
@click.pass_obj
def doctor(runtime: Runtime, codes: bool) -> None:
    """Check the ledger, or print the refusal catalogue."""
    if codes:
        from demurly.specs.errors import describe_codes

        catalogue = describe_codes()
        emit(
            catalogue,
            as_json=runtime.as_json,
            text=table(catalogue, ["code", "exit_status", "summary"]),
        )
        return
    report = {**diagnose(runtime.open()), "version": __version__}
    emit(
        report,
        as_json=runtime.as_json,
        text=table(
            [
                {"check": item["check"], "ok": item["ok"], "count": item["count"]}
                for item in report["checks"]
            ],
            ["check", "ok", "count"],
        )
        + f"\nversion\t{__version__}\nresult\t{'healthy' if report['ok'] else 'problems found'}",
    )
    if not report["ok"]:
        raise SystemExit(1)


@click.command("upgrade")
@click.pass_obj
def upgrade(runtime: Runtime) -> None:
    """Apply missing migrations and report the ledger version."""
    db = runtime.open()
    emit(
        {"schema_version": db.schema_version, "applied": db.upgrades},
        as_json=runtime.as_json,
        text=f"schema {db.schema_version} applied {db.upgrades}",
    )


def register(group: click.Group) -> None:
    """Attach the administrative commands to the root group."""
    group.add_command(init)
    group.add_command(upgrade)
    group.add_command(doctor)
    group.add_command(health)
