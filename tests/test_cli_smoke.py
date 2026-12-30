"""Every command in the CLI, run once with the least it needs to be legal.

A command that is documented, registered and then raises on its own arguments is
the failure this catches: the parser knows it, so it is listed, but nothing ever
ran it. The test builds the smallest legal argument list for each command from
the parser itself and requires an answer - an exit status and something printed -
rather than an exception.
"""

from __future__ import annotations

from pathlib import Path

import click
import pytest

from demurly.cli import (
    admin_cmds,
    billing_cmds,
    clock_cmds,
    customer_cmds,
    dispute_cmds,
    equipment_cmds,
    move_cmds,
    payment_cmds,
    pricing_cmds,
    registry_cmds,
    report_cmds,
    transfer_cmds,
)
from demurly.cli.main import cli, main
from demurly.store.db import Database


def _registered() -> click.Group:
    """The CLI with every command module attached, as `main` builds it."""
    for module in (
        admin_cmds,
        transfer_cmds,
        registry_cmds,
        equipment_cmds,
        move_cmds,
        clock_cmds,
        customer_cmds,
        pricing_cmds,
        billing_cmds,
        dispute_cmds,
        payment_cmds,
        report_cmds,
    ):
        module.register(cli)
    return cli


def _commands() -> list[tuple[str, ...]]:
    """Every runnable command path in the CLI, groups excluded."""
    found: list[tuple[str, ...]] = []

    def walk(node: click.Command, prefix: tuple[str, ...]) -> None:
        if not isinstance(node, click.Group):
            found.append(prefix)
            return
        for name, child in node.commands.items():
            walk(child, (*prefix, name))

    walk(_registered(), ())
    return found


def _sample(param: click.Parameter, workdir: Path) -> str:
    """The least a required option can be given and still be legal."""
    kind = param.type
    if isinstance(kind, click.Choice):
        return str(kind.choices[0])
    if isinstance(kind, click.types.IntParamType):
        return "1"
    if isinstance(kind, click.types.FloatParamType):
        return "1"
    if isinstance(kind, click.Path):
        return str(workdir / "file.csv")
    return "x"


def _arguments(path: tuple[str, ...], command: click.Command, workdir: Path) -> list[str]:
    arguments = [*path]
    for param in command.params:
        if not isinstance(param, click.Option) or not param.required:
            continue
        arguments.extend((param.opts[0], _sample(param, workdir)))
    return arguments


@pytest.mark.parametrize("path", _commands(), ids=lambda path: " ".join(path))
def test_a_command_answers_instead_of_raising(
    path: tuple[str, ...], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An answer is an exit status and a message; a traceback is neither."""
    ledger = tmp_path / "ledger.db"
    Database.create(ledger).close()
    command = _registered()
    for part in path:
        command = command.commands[part]  # type: ignore[attr-defined]
    arguments = ["--db", str(ledger), *_arguments(path, command, tmp_path)]
    capsys.readouterr()
    status = main(arguments)
    printed = capsys.readouterr()
    assert isinstance(status, int)
    assert status in {0, 1, 2}
    assert (printed.out + printed.err).strip(), f"{' '.join(path)} said nothing"
