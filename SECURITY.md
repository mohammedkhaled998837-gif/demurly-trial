# Security

## The surface

Demurly is a local command line tool over one SQLite file. It has no network
listener, no daemon, no HTTP client and no plugin mechanism. The attack surface
is the operator's own input: arguments, import files and the ledger file.

## What the tool enforces

- **File permissions.** A new ledger is created with mode `0600`; backups are
  written `0600`; a restore writes the restored file `0600`.
- **Bound parameters.** Every value reaching SQL is a bound parameter. The only
  interpolated identifiers come from a closed tuple of table names in
  `domain/admin.py` and `domain/importexport.py`; no user string is ever
  interpolated into SQL.
- **Exact money.** Amounts are integer cents parsed with `Decimal`. A fraction
  of a cent is refused (`DEMU-1005`), never rounded.
- **Named actors.** Every mutation requires `--actor`; a blank actor is refused
  (`DEMU-1011`) and the database constraint enforces the same rule.
- **No silent defaults.** Unknown enum tokens, unknown import columns, missing
  tariffs and incomplete clocks are refusals, not zero charges.
- **Verified restores.** A restore checks the manifest format marker, the
  SHA-256 of the database, the schema version, SQLite's `integrity_check` and
  the foreign-key check before the file is handed over.

## What the tool does not claim

**The actor is attribution, not authentication.** Anyone who can run the CLI can
write any actor name. The audit trail answers "what did the desk record", not
"who was at the keyboard". If that distinction matters, run the tool under an
account that only the intended operators can use, and keep the ledger on a
filesystem with real access control.

**The ledger is not encrypted at rest.** SQLite encryption is out of scope; use
full-disk encryption or an encrypted volume.

**Segregation of duties is procedural.** The dispute workflow refuses a decision
by the person who opened the dispute, but nothing stops one operator from using
two names. It is a speed bump that makes the intent explicit, not a control that
survives a determined user.

## Reporting a problem

Open an issue with the refusal code, the command, and a redacted ledger if one
is needed. Do not attach a production ledger: it holds customer names and
billing addresses.

## Dependencies and advisories

The audit covers the **runtime set**: what `requirements.lock` pins and a user
actually installs. `scripts/audit_runtime.py` runs it in CI with `--no-deps`, so
the audit tool's own resolver cannot wander into the build toolchain, and it
refuses when the lock drifts from `pyproject.toml`.

The development toolchain (`pytest`, `pytest-cov`, `hypothesis`, `ruff`, `mypy`,
`pip-audit` and their dependencies) is deliberately outside that audit. A CVE in
a package that is never installed with the tool is not a vulnerability in the
tool, and it is not made to pass by weakening the gate.

A finding in the runtime set is fixed by raising the pin. If no fixed release
supports the Python versions this project declares, the skip is recorded here,
next to the advisory, with the reason it cannot be reached, and the same reason
is written beside the line in `requirements.lock`.
