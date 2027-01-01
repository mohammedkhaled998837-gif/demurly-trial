"""The command line entry point: parse, call the domain, format the answer.

Every command returns a payload and every refusal is a :class:`DemurlyError`.
``main`` turns that refusal into the documented exit status - 2 for unusable
input or environment, 1 for a negative answer - prints it once, and writes one
structured log line about the run.
"""

from __future__ import annotations

import json
import sys
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path

import click

from demurly.cli import error_tracking, logging_setup
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.specs.version import __version__
from demurly.store.db import Database


@dataclass
class Runtime:
    """Everything a command needs from the root options."""

    db_path: Path | None
    as_json: bool
    log_level: str = "warning"
    _database: Database | None = field(default=None, repr=False)

    def open(self) -> Database:
        """Open the ledger once per invocation."""
        if self.db_path is None:
            raise DemurlyError(
                ErrorCode.DATABASE_MISSING,
                "pass --db PATH (or set DEMURLY_DB) to name the ledger",
                field="db",
            )
        if self._database is None:
            from demurly.store.history import project
            from demurly.store.money_days import check_window

            ctx = click.get_current_context(silent=True)
            params = ctx.params if ctx else {}
            check_window(
                params.get("start_on") or params.get("start_from"),
                params.get("end_on") or params.get("start_to"),
            )
            self._database = Database.open(self.db_path)
            if self._database.upgrades:
                click.echo(
                    f"Upgraded to schema {self._database.schema_version}. "
                    f'Upgrade command: demurly --db "{self.db_path}" upgrade',
                    err=True,
                )
            conn = self._database.connection
            unknown = conn.execute("""SELECT (SELECT count(*) FROM invoices WHERE status='void'
                AND voided_on IS NULL)+(SELECT count(*) FROM payment_allocations
                WHERE applied_on IS NULL)+(SELECT count(*) FROM cheque_history
                WHERE settled_on IS NULL)+(SELECT count(*) FROM released_allocations
                WHERE applied_on IS NULL)""").fetchone()[0]
            if unknown:
                click.echo(
                    f"Missing audit dates for {unknown} money events. "
                    "Undated events omitted from dated movements.",
                    err=True,
                )
            if conn.execute("SELECT 1 FROM period_terms WHERE tiers_json IS NULL").fetchone():
                click.echo(
                    "Missing original tariff tiers after a legacy revision. "
                    "Check the pre-revision backup before correcting those periods.",
                    err=True,
                )
            if conn.execute("""SELECT 1 FROM invoices v WHERE v.status='void'
                    AND NOT EXISTS (SELECT 1 FROM archived_lines WHERE invoice_id=v.id)
                    """).fetchone():
                click.echo(
                    "Legacy void has no saved invoice lines. Only the header totals survive.",
                    err=True,
                )
            if ctx and ctx.parent:
                path = (ctx.parent.info_name, ctx.info_name)
                if (
                    path[0] in {"report", "export"}
                    or path
                    in {
                        ("customer", "page"),
                        ("booking", "show"),
                        ("clock", "list"),
                        ("plan", "show"),
                    }
                    or ctx.info_name == "statement"
                ):
                    day = params.get("as_of") or params.get("end_on") or params.get("start_to")
                    if day:
                        project(conn, day)
        return self._database

    def close(self) -> None:
        """Close the ledger if it was opened."""
        if self._database is not None:
            self._database.close()
            self._database = None


_RUNTIME: Runtime | None = None


@click.group()
@click.option(
    "--db",
    "db_path",
    type=click.Path(path_type=Path, dir_okay=False),
    envvar="DEMURLY_DB",
    default=None,
    help="Path to the ledger database.",
)
@click.option("--json", "as_json", is_flag=True, help="Emit machine-readable JSON.")
@click.option(
    "--log-level",
    type=click.Choice(["debug", "info", "warning", "error"]),
    envvar="DEMURLY_LOG_LEVEL",
    default="warning",
    show_default=True,
    help="Structured JSON log level on stderr.",
)
@click.version_option(version=__version__, prog_name="demurly")
@click.pass_context
def cli(ctx: click.Context, db_path: Path | None, as_json: bool, log_level: str) -> None:
    """Demurrage and detention billing control for container equipment."""
    global _RUNTIME
    logging_setup.configure(log_level)
    _RUNTIME = Runtime(db_path=db_path, as_json=as_json, log_level=log_level)
    ctx.obj = _RUNTIME


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return the process exit status."""
    from demurly.cli import (
        admin_cmds,
        billing_cmds,
        cheque_cmds,
        clock_cmds,
        credit_cmds,
        customer_cmds,
        dispute_cmds,
        equipment_cmds,
        instalment_cmds,
        move_cmds,
        payment_cmds,
        pricing_cmds,
        promise_cmds,
        registry_cmds,
        report_cmds,
        transfer_cmds,
    )

    for module in (
        admin_cmds,
        transfer_cmds,
        registry_cmds,
        equipment_cmds,
        customer_cmds,
        move_cmds,
        pricing_cmds,
        clock_cmds,
        billing_cmds,
        cheque_cmds,
        dispute_cmds,
        payment_cmds,
        promise_cmds,
        credit_cmds,
        instalment_cmds,
        report_cmds,
    ):
        module.register(cli)
    reporting_on = error_tracking.init_error_tracking()
    arguments = list(argv) if argv is not None else sys.argv[1:]
    started = time.perf_counter()
    outcome = {"status": "ok", "error": None}
    try:
        cli.main(args=arguments, prog_name="demurly", standalone_mode=False)
        return 0
    except DemurlyError as error:
        outcome = {"status": "refused", "error": error.code.code}
        _report_error(error, _RUNTIME)
        return int(error.exit_status)
    except SystemExit as exit_request:
        status = int(exit_request.code or 0)
        outcome = {"status": "ok" if status == 0 else "partial", "error": None}
        return status
    except click.ClickException as error:
        outcome = {"status": "usage", "error": None}
        error.show()
        return 2
    except click.exceptions.Abort:
        outcome = {"status": "aborted", "error": None}
        click.echo("aborted", err=True)
        return 2
    except Exception as error:
        outcome = {"status": "crashed", "error": type(error).__name__}
        error_tracking.capture(error)
        if not reporting_on:
            logging_setup.logger().error(
                "crash",
                command=" ".join(_command_path(arguments)),
                error=type(error).__name__,
                traceback=traceback.format_exc(),
            )
        raise
    finally:
        runtime = _RUNTIME
        if runtime is not None:
            runtime.close()
        logging_setup.logger().info(
            "command",
            command=" ".join(_command_path(arguments)),
            actor=_actor_from(arguments),
            status=outcome["status"],
            error=outcome["error"],
            duration_ms=round((time.perf_counter() - started) * 1000, 3),
        )


def _report_error(error: DemurlyError, runtime: Runtime | None) -> None:
    if runtime is not None and runtime.as_json:
        click.echo(json.dumps({"error": error.as_dict()}, indent=2), err=True)
        return
    click.echo(f"error {error.code.code}: {error.detail}", err=True)
    if error.hint:
        click.echo(f"hint: {error.hint}", err=True)


def _command_path(argv: list[str]) -> list[str]:
    """The group path from an argument list, ignoring options and their values."""
    path: list[str] = []
    skip_next = False
    for argument in argv:
        if skip_next:
            skip_next = False
            continue
        if argument.startswith("--"):
            if "=" not in argument:
                skip_next = argument in {"--db", "--log-level"}
            continue
        if not path:
            path.append(argument)
            continue
        if len(path) == 1 and not argument.startswith("-"):
            path.append(argument)
            break
    return path


def _actor_from(argv: list[str]) -> str | None:
    """The actor passed on the command line, for the log line only."""
    for index, argument in enumerate(argv):
        if argument == "--actor" and index + 1 < len(argv):
            return argv[index + 1]
        if argument.startswith("--actor="):
            return argument.split("=", 1)[1]
    return None
