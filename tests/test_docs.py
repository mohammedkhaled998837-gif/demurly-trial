"""The documented command surface must exist, and the refusal table must match the code."""

from __future__ import annotations

from pathlib import Path

import click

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
from demurly.cli.main import cli
from demurly.specs.errors import ErrorCode, describe_codes

REPO_ROOT = Path(__file__).resolve().parent.parent

DOCUMENTED_COMMANDS = (
    ("init",),
    ("upgrade",),
    ("doctor",),
    ("health",),
    ("location", "add"),
    ("location", "list"),
    ("location", "holiday", "add"),
    ("location", "holiday", "import"),
    ("location", "holiday", "list"),
    ("carrier", "add"),
    ("carrier", "list"),
    ("customer", "add"),
    ("customer", "update"),
    ("customer", "list"),
    ("customer", "credit-check"),
    ("customer", "page"),
    ("customer", "limit"),
    ("customer", "retire"),
    ("type", "add"),
    ("type", "list"),
    ("container", "add"),
    ("container", "list"),
    ("container", "show"),
    ("container", "retire"),
    ("booking", "open"),
    ("booking", "close"),
    ("booking", "list"),
    ("booking", "show"),
    ("booking", "free-days"),
    ("move", "record"),
    ("move", "correct"),
    ("move", "remove"),
    ("move", "list"),
    ("tariff", "add"),
    ("tariff", "revise"),
    ("tariff", "list"),
    ("tariff", "negotiate"),
    ("tariff", "negotiated"),
    ("tariff", "renegotiate"),
    ("tariff", "retire"),
    ("clock", "preview"),
    ("clock", "compute"),
    ("clock", "compute-booking"),
    ("clock", "list"),
    ("clock", "show"),
    ("clock", "open"),
    ("clock", "reprice"),
    ("clock", "stop"),
    ("clock", "stops"),
    ("clock", "void"),
    ("clock", "waive"),
    ("dispute", "open"),
    ("dispute", "decide"),
    ("dispute", "extend"),
    ("dispute", "list"),
    ("dispute", "reopen"),
    ("invoice", "create"),
    ("invoice", "preview"),
    ("invoice", "run"),
    ("invoice", "show"),
    ("invoice", "list"),
    ("invoice", "credit"),
    ("invoice", "void"),
    ("invoice", "interest"),
    ("invoice", "write-off"),
    ("invoice", "reverse-credit"),
    ("invoice", "reverse-write-off"),
    ("payment", "apply"),
    ("payment", "unapply"),
    ("payment", "settle"),
    ("promise", "add"),
    ("promise", "extend"),
    ("promise", "chase"),
    ("promise", "chases"),
    ("promise", "follow-ups"),
    ("credit", "hold"),
    ("credit", "release"),
    ("credit", "holds"),
    ("credit", "policy"),
    ("credit", "policies"),
    ("credit", "policy-remove"),
    ("cheque", "add"),
    ("cheque", "clear"),
    ("cheque", "bounce"),
    ("cheque", "redeposit"),
    ("cheque", "replace"),
    ("cheque", "cancel"),
    ("cheque", "list"),
    ("plan", "open"),
    ("plan", "pause"),
    ("plan", "revise"),
    ("plan", "settle"),
    ("plan", "cancel"),
    ("plan", "show"),
    ("plan", "list"),
    ("promise", "list"),
    ("promise", "keep"),
    ("promise", "break"),
    ("payment", "record"),
    ("payment", "reverse"),
    ("payment", "show"),
    ("payment", "list"),
    ("report", "ageing"),
    ("report", "overdue"),
    ("report", "monthly"),
    ("report", "metrics"),
    ("report", "cheque-flow"),
    ("report", "free-day-drift"),
    ("report", "payment-methods"),
    ("report", "dispute-outcomes"),
    ("report", "limit-history"),
    ("report", "carrier-scorecard"),
    ("report", "billing-lag"),
    ("report", "clock-stops"),
    ("report", "stop-overlaps"),
    ("report", "promise-extensions"),
    ("report", "cheque-redeposits"),
    ("report", "dispute-ageing"),
    ("report", "unbilled-age"),
    ("report", "limit-breaches"),
    ("report", "promise-breaks"),
    ("report", "cheque-returns"),
    ("report", "tariff-gaps"),
    ("report", "credit-note-reasons"),
    ("report", "turn-outliers"),
    ("report", "write-off-ageing"),
    ("report", "unchased-breaks"),
    ("report", "stop-backdating"),
    ("report", "hold-billing"),
    ("report", "promise-lateness"),
    ("report", "late-claims"),
    ("report", "plan-shortfall"),
    ("report", "zero-billed"),
    ("report", "cheque-clearing"),
    ("report", "cheque-unpresented"),
    ("report", "tariff-zero-rates"),
    ("report", "free-day-overrun"),
    ("report", "duplicate-promises"),
    ("report", "write-off-recovery"),
    ("report", "turn-drift"),
    ("report", "terms-mismatch"),
    ("report", "stale-tariffs"),
    ("report", "promise-coverage"),
    ("report", "promise-band-mix"),
    ("report", "limit-headroom"),
    ("report", "hold-ageing"),
    ("report", "far-out-promises"),
    ("report", "invoice-outliers"),
    ("report", "free-day-spread"),
    ("report", "claim-window-usage"),
    ("report", "promise-takers"),
    ("report", "tariff-usage"),
    ("report", "revenue-concentration"),
    ("report", "cheque-lag"),
    ("report", "free-day-cost"),
    ("report", "hold-reasons"),
    ("report", "dispute-recovery"),
    ("report", "invoice-size-mix"),
    ("report", "customer-scorecard"),
    ("report", "cheque-bank-mix"),
    ("report", "write-off-reasons"),
    ("report", "waiver-reasons"),
    ("report", "stop-reasons"),
    ("report", "container-turn"),
    ("report", "plan-slippage"),
    ("report", "chase-effect"),
    ("report", "worklist"),
    ("report", "statements"),
    ("report", "roll-forward"),
    ("report", "risk"),
    ("report", "hold-history"),
    ("report", "stalled"),
    ("report", "charge-mix"),
    ("report", "dormant"),
    ("report", "drawer"),
    ("report", "unpriced"),
    ("report", "late-vs-terms"),
    ("report", "time-bar"),
    ("report", "held"),
    ("report", "accrual"),
    ("report", "cashflow"),
    ("report", "promises"),
    ("report", "dso"),
    ("report", "collections"),
    ("report", "provision"),
    ("report", "credit-review"),
    ("report", "call-list"),
    ("report", "dunning"),
    ("report", "cheque-bounces"),
    ("report", "cheques"),
    ("report", "plans-lost"),
    ("report", "instalments"),
    ("report", "terms-drift"),
    ("report", "shortfalls"),
    ("report", "segments"),
    ("report", "unbilled"),
    ("report", "revenue"),
    ("report", "disputes"),
    ("report", "exposure"),
    ("report", "operations"),
    ("report", "utilisation"),
    ("report", "credits"),
    ("report", "vat"),
    ("report", "interest"),
    ("report", "write-offs"),
    ("report", "dispute-decision-lag"),
    ("report", "audit-activity"),
    ("report", "free-day-by-customer"),
    ("report", "line-count-mix"),
    ("report", "stop-share-of-clock"),
    ("report", "partial-payers"),
    ("report", "clock-stops-by-carrier"),
    ("report", "cheque-customer-mix"),
    ("report", "stop-days-by-month"),
    ("report", "write-off-vs-credit"),
    ("report", "dispute-reason-mix"),
    ("report", "payment-size-mix"),
    ("report", "move-count-mix"),
    ("report", "stop-reason-by-carrier"),
    ("report", "cheque-status-mix"),
    ("report", "invoice-discount-mix"),
    ("report", "audit-entity-mix"),
    ("report", "promise-amount-mix"),
    ("report", "hold-customer-mix"),
    ("report", "collection-lag"),
    ("report", "adjustment-lag"),
    ("report", "stop-coverage"),
    ("report", "invoice-vat-mix"),
    ("report", "invoice-terms-mix"),
    ("report", "hold-days-mix"),
    ("report", "carrier-container-mix"),
    ("report", "free-day-utilisation"),
    ("report", "line-value"),
    ("report", "payment-frequency"),
    ("report", "stop-day-cost"),
    ("report", "audit-action-mix"),
    ("report", "dispute-age-by-reason"),
    ("report", "invoice-status-mix"),
    ("report", "waiver-by-customer"),
    ("report", "credit-note-size-mix"),
    ("report", "tariff-version-mix"),
    ("report", "shared-payments"),
    ("report", "stop-by-actor"),
    ("report", "hold-by-placer"),
    ("report", "move-kind-mix"),
    ("report", "plan-size-mix"),
    ("report", "credit-balance-mix"),
    ("report", "promise-kept-days"),
    ("report", "container-status-mix"),
    ("statement",),
    ("audit", "list"),
    ("import", "containers"),
    ("import", "customers"),
    ("import", "moves"),
    ("import", "bookings"),
    ("import", "tariffs"),
    ("import", "locations"),
    ("import", "carriers"),
    ("import", "payments"),
    ("export", "invoices"),
    ("export", "periods"),
    ("export", "statement"),
    ("export", "held"),
    ("export", "disputes"),
    ("export", "cashflow"),
    ("export", "promises"),
    ("export", "dso"),
    ("export", "interest"),
    ("export", "collections"),
    ("export", "provision"),
    ("export", "credit-review"),
    ("export", "call-list"),
    ("export", "shortfalls"),
    ("export", "segments"),
    ("export", "dunning"),
    ("export", "terms-drift"),
    ("export", "follow-ups"),
    ("export", "credit-holds"),
    ("export", "cheque-bounces"),
    ("export", "plan-losses"),
    ("export", "accrual"),
    ("export", "cheques"),
    ("export", "instalments"),
    ("export", "ageing"),
    ("export", "pack"),
    ("export", "vat"),
    ("export", "customers"),
    ("export", "containers"),
    ("export", "bookings"),
    ("backup", "create"),
    ("restore",),
)


def _registered() -> click.Group:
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
        cheque_cmds,
        dispute_cmds,
        payment_cmds,
        promise_cmds,
        credit_cmds,
        instalment_cmds,
        report_cmds,
    ):
        module.register(cli)
    return cli


def test_every_documented_command_exists() -> None:
    group = _registered()
    missing: list[str] = []
    for path in DOCUMENTED_COMMANDS:
        node: click.Command = group
        for part in path:
            if not isinstance(node, click.Group) or part not in node.commands:
                missing.append(" ".join(path))
                break
            node = node.commands[part]
    assert missing == []


def test_the_reference_documents_every_command() -> None:
    reference = (REPO_ROOT / "docs" / "command-reference.md").read_text(encoding="utf-8")
    missing = [
        " ".join(path) for path in DOCUMENTED_COMMANDS if f"`{' '.join(path)}" not in reference
    ]
    assert missing == []


def test_the_catalogue_codes_are_unique_and_ordered() -> None:
    codes = [entry["code"] for entry in describe_codes()]
    assert len(codes) == len(set(codes))
    assert codes == sorted(codes)
    assert len(codes) == len(list(ErrorCode))


def test_every_error_has_a_documented_exit_status() -> None:
    for entry in describe_codes():
        assert entry["exit_status"] in {1, 2}
        assert entry["summary"]


def test_ci_blocks_on_the_checks_it_must_and_only_reports_near_duplicates() -> None:
    """A red build has to mean something, and repeated code is part of that."""
    import pathlib

    workflow = pathlib.Path(".github/workflows/ci.yml").read_text(encoding="utf-8")
    for blocking in (
        "ruff check src tests",
        "mypy src",
        "pytest",
        "ruff check --select S src",
        "python tools/duplication.py . --ceiling",
    ):
        assert blocking in workflow, blocking
        step = workflow.split(blocking)[0].rsplit("- name:", 1)[-1]
        assert "continue-on-error" not in step, f"{blocking} must fail the build"
    report = workflow.split("Near-duplicate report", 1)[1].split("- name:", 1)[0]
    assert "continue-on-error: true" in report


def test_every_action_is_pinned_to_a_commit() -> None:
    """A tag can be moved to other code; a commit cannot."""
    import pathlib
    import re

    for path in sorted(pathlib.Path(".github/workflows").glob("*.yml")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if "uses:" in line:
                assert re.search(r"@[0-9a-f]{40}(\s|$)", line), f"{path.name}: {line.strip()}"


def test_no_command_is_listed_twice_as_documented() -> None:
    assert len(DOCUMENTED_COMMANDS) == len(set(DOCUMENTED_COMMANDS))


def test_commands_hold_no_query() -> None:
    """docs/architecture.md promises it, so the code is asked."""
    import pathlib

    offenders = [
        path.name
        for path in sorted(pathlib.Path("src/demurly/cli").rglob("*.py"))
        if ".execute(" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_every_command_in_the_cli_is_documented() -> None:
    """A command nobody wrote down is a command nobody will use."""
    group = _registered()
    documented = {" ".join(path) for path in DOCUMENTED_COMMANDS}

    def walk(node: click.Command, prefix: tuple[str, ...]) -> list[str]:
        if not isinstance(node, click.Group):
            return [" ".join(prefix)]
        found: list[str] = []
        for name, child in node.commands.items():
            found.extend(walk(child, (*prefix, name)))
        return found

    undocumented = [path for path in walk(group, ()) if path not in documented]
    assert undocumented == []


def test_every_documented_command_parses_from_the_parser(capsys) -> None:
    """A documented command the parser does not know is an "invalid choice"."""
    from demurly.cli.main import main

    broken: list[str] = []
    for path in DOCUMENTED_COMMANDS:
        capsys.readouterr()
        if main([*path, "--help"]) != 0:
            broken.append(" ".join(path))
    assert broken == []


def test_every_command_the_newest_changelog_section_names_is_in_the_parser() -> None:
    """A release note that names a command nobody can type is a broken promise."""
    import re

    from demurly.cli.main import cli

    text = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    newest = text.split("\n## [", 2)[1] if text.count("\n## [") >= 2 else text
    named = {
        match
        for match in re.findall(r"`([a-z][a-z-]*(?: [a-z][a-z-]*){0,2})`", newest)
        if match.split()[0] in cli.commands
    }
    missing: list[str] = []
    for path in sorted(named):
        node = cli
        for part in path.split():
            if not hasattr(node, "commands") or part not in node.commands:
                missing.append(path)
                break
            node = node.commands[part]
    assert missing == []


def test_the_readme_documents_the_money_rules() -> None:
    """The README's promises about money are the ones a desk relies on."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    for rule in (
        "A receipt is never deleted",
        "A credit note settles without erasing",
        "A document that was wrong is withdrawn, not deleted",
        "Voiding says the invoice never was",
    ):
        assert rule in readme


def test_the_runbook_keeps_its_recovery_steps() -> None:
    """A runbook that loses a recovery step is a desk that improvises."""
    runbook = (REPO_ROOT / "docs" / "runbook.md").read_text(encoding="utf-8")
    for step in (
        "invoice reverse-credit",
        "invoice reverse-write-off",
        "make release VERSION=",
        "--as-of",
        "invoice void",
    ):
        assert step in runbook


def test_no_reference_row_runs_onto_the_next_one() -> None:
    """A row joined to its neighbour still parses as documentation nobody can read."""
    reference = (REPO_ROOT / "docs" / "command-reference.md").read_text(encoding="utf-8")
    joined = [line for line in reference.splitlines() if "\\n|" in line or line.count("| `") > 2]
    assert joined == []
