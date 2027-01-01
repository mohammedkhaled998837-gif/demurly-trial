# Contributing

## Local setup

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.lock
pip install -e .
```

## The gates

Every change must pass all of them before it is proposed:

```bash
ruff format --check src tests
ruff check src tests
mypy src
pytest --cov=demurly --cov-branch --cov-report=term-missing
```

The coverage floor lives in `pyproject.toml` and only ever ratchets up. CI runs
the same commands on Python 3.10, 3.11 and 3.12 across Linux, macOS and Windows.

Tests, lint (including ruff's `S` security rules), types and the security
rules step fail the build.

### Which gate runs where

There are two classes, and every gate is declared in exactly one of them.

- **Local gates** run offline on any machine, so they stop both the batch and the
  tag: `ruff format --check src tests`, `ruff check src tests`, `mypy src`,
  `ruff check --select S src`, and `pytest` with the coverage floor. The same
  commands with the same numbers are in
  `scripts/release.py` and in `.github/workflows/ci.yml`, and
  `tests/test_gate_consistency.py` fails when one side drifts.
- **CI-only gates** need the network or docker, so they cannot run where the tag
  is cut: `pip-audit`, run by `scripts/audit_runtime.py` over the runtime lock
  only and with `--no-deps`, the fresh-install gate
  (`scripts/fresh_install.py`, which builds a new virtual environment and runs the
  whole suite inside it), and the container build with its smoke test. They stop the batch
  and only the batch. They are never made `continue-on-error`: a red result there
  is a result to fix.

  The audit covers what a user installs, not the toolchain that builds this repo.
  A CVE in a development-only package - `pytest`, `ruff`, `mypy`, `pip-audit`
  itself and their dependencies - does not gate the build and is not worked
  around by turning the step green. A CVE in the runtime set is fixed by raising
  the pin, or by a documented skip beside the line naming the advisory and why it
  cannot be reached; the file is `SECURITY.md`.

`continue-on-error` is allowed on one step only, the duplication report (the
programme's script plus the pylint duplicate-code pass). It is a measurement and
not a gate, because the ceiling it compares with belongs to the programme rather
than to this repository. The guard test
refuses any other non-blocking step.

**Proving a fix fails before it.** An editable install can resolve the package
from the working tree even when you think you are testing an old one, so a
"before" run can pass while proving nothing. The recipe that holds:

```sh
git worktree add /tmp/before v0.39.0
cp /tmp/probe.py /tmp/before/tests/            # a self-contained probe
cd /tmp/before
PYTHONPATH=/tmp/before/src python -c "import demurly; print(demurly.__file__)"
PYTHONPATH=/tmp/before/src python -m pytest -q tests/probe.py
git worktree remove --force /tmp/before
```

The printed module path must be inside the worktree. If it points at the working
tree, the proof is void: write the probe so it imports only what the old tag has,
or install the package into a venv inside the worktree.

Guard files - the workflow, the release script, the command reference, the
CHANGELOG, the README and the test floor - are listed in
[`docs/guards.md`](docs/guards.md) with the test that fails if one of them loses a
case or disappears. A test file is never deleted or replaced: a change adds to
it. The number of collected tests has a floor in `.test-count`, checked by a test
and by the release script; raising it is part of a release commit, and lowering
it is only allowed when cases became `parametrize`, which the CHANGELOG says.

A version tag is only ever written by `make release VERSION=x.y.z`, which runs
`scripts/release.py`. It refuses on a dirty tree, on a version that disagrees
between `pyproject.toml`, `specs/version.py` and the top of the CHANGELOG, on a
tag that already exists, and on any red gate - tests, lint, format, types and the
security rules. `--dry-run` runs every check and writes nothing. Tags are never
moved or recreated: a release that needs repair is repaired by the next version. Duplication is
measured, not gated: `tools/duplication.py` and the pylint duplicate-code pass
run with `continue-on-error`, print their figures into the log, and the number is
written into the CHANGELOG of the release that changed it. The ceiling those
scripts use is fixed on purpose - it is not moved to turn a build green.

## Dependency updates

Dependabot opens the pull requests weekly for pip, GitHub Actions and the
Dockerfile. Whoever is on the repository that week takes them, and the routine is
the same every time:

1. Take the pull request, or raise the pin by hand in `requirements.lock` (the
   runtime set) or `requirements-dev.lock` (the toolchain).
2. Run the local gates: `make check` (the same four gates), then
   `python3 scripts/audit_runtime.py` for the runtime set.
3. Write the figure into the CHANGELOG of the release that carries the bump, and
   release through `make release VERSION=x.y.z` so the tag and the gates agree.

A security advisory in the runtime set is acted on when it lands, not on the
weekly cadence: `pip-audit` fails the batch, the pin goes up in the same change,
and if no fixed release supports the declared Python versions the skip is written
into `SECURITY.md` next to the advisory with the reason it cannot be reached.

## Conventions

- **Layering.** `specs` → `store` → `domain` → `cli`. A command may call one
  domain function; a domain function may call repositories; nothing below
  `cli` prints.
- **One home per fact.** Money parsing lives in `domain/money.py`, day counting
  in `domain/calendar.py`, tier arithmetic in `domain/tariffs.py`. Search before
  adding a helper.
- **Refusals.** Raise `DemurlyError` with a code from the catalogue. Never
  return a sentinel, never clamp, never skip silently. New codes are appended,
  never reused.
- **SQL.** Bound parameters only; optional filters as nullable parameters;
  identifiers only from a closed tuple. One query per concern, not per row.
- **Transactions.** One `Database.transaction()` per operation; nested calls
  become savepoints.
- **Tests assert outcomes.** Exact cents, exact dates, exact refusal codes and
  exit statuses. No tests that assert a list is non-empty.
- **Commits.** One real change each, with a message that says what changed and
  why. No generated code, no formatting-only churn mixed with behaviour.

## Adding a migration

Append to `MIGRATIONS` in `specs/schema.py` with the next number. The runner
refuses a gap or a name mismatch, so a migration that has shipped can never be
edited in place.

## Working notes

Keep scratch notes, measurement scripts and grade reports outside the
repository. `tests/test_hygiene.py` fails the build if a notes file, cache or
secret ever appears in the tracked tree.

The security rules (ruff's `S` set) run inside the same lint
step, so a hardcoded secret or a shell call fails the gate with the rest of the
lint findings.
