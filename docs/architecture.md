# Architecture

Demurly is four layers and one rule: each layer may call the one below it and
never the one above.

```
cli/      parse arguments, call a domain service, format the payload
domain/   rules: clocks, tiers, decisions, invoices, reports, imports
store/    SQLite: connection policy, migrations, repositories, report queries
specs/    vocabulary: enums, refusal catalogue, schema catalogue, version
```

## Why these seams

**`specs` has no behaviour.** Enums parse strictly and refuse unknown tokens;
the refusal catalogue maps a stable code to an exit status; the schema catalogue
is a tuple of numbered migrations. Nothing imports `store` from `specs`, so the
vocabulary can be read on its own.

**`store` owns SQL and nothing else.** Every repository function takes an open
connection and returns plain dictionaries. There is no ORM, no lazy loading and
no object graph: the domain composes the rows it needs in one query per concern.
Report queries live in `store/reports.py` and are set-based, so a report never
runs a query per row.

**`domain` owns the rules.** This is where a clock becomes days and days become
cents (`domain/clock.py`, `domain/tariffs.py`), where a move is checked against
the container's state (`domain/moves.py`), where a dispute freezes a period
(`domain/disputes.py`) and where an invoice is built and settled
(`domain/invoices.py`). Domain functions accept a `Database` and open exactly
one transaction per operation.

**`cli` is thin.** Commands parse options, call one domain function and pass the
payload to `cli/render.py`. No command contains a SQL statement or an
arithmetic rule.

## Transactions

Every mutation runs inside `Database.transaction()`, which issues
`BEGIN IMMEDIATE` at the outermost level and a savepoint when nested. That means:

- a rule that reads before it writes (does this clock already have a period?)
  reads inside the same lock that protects the write;
- an import can wrap a whole file in one transaction while each row gets its own
  savepoint, so one bad row is skipped and the rest land;
- a failure anywhere rolls the whole operation back, audit rows included.

SQLite is opened with `foreign_keys = ON`, `journal_mode = DELETE` and
`synchronous = FULL`, and the ledger file is created with mode `0600`.

## Money and time

Money is an integer number of cents, parsed from text with `Decimal`. A value
with a fraction of a cent raises `DEMU-1005` rather than rounding.

Dates are calendar dates stored as `YYYY-MM-DD`. A clock is the pair of moves
that bound it; elapsed days are counted after the opening day and up to and
including the closing day, either as calendar days or as working days against
the opening location's holiday calendar. Tiers are progressive: day 6 at the
second tier's rate never reprices days 1 to 5.

## Free-time adjustments

A tariff carries the standard free days. A booking can carry negotiated
adjustments on top, stored one row per negotiation with its reason and author,
summed at pricing time and clamped at zero. A negative adjustment is how a
contract with less free time than the standard tariff is represented.

## Migrations

`specs/schema.py` holds a tuple of numbered migrations. `Database.apply_migrations`
refuses a ledger whose applied versions are not contiguous, refuses a version
whose recorded name does not match the catalogue, and applies each pending
migration in its own transaction. There is no down-migration: a mistake is fixed
by the next migration forward.

## Where the modules split

The exports split by who reads them: `csv_export.py` for the accounting files,
`csv_export_accounting.py` for the pack and the statement, `csv_export_credit.py`
for the controller's review, and `csv_export_registers.py` and
`csv_export_desk.py` for the working lists a person prints and works down. A
column added to the cheque file cannot touch the ageing file.

## Open clocks and accrual

`store/moves.py` can list the clocks that have started and not been closed. The
accrual report prices each one against the day being reported, which is the same
arithmetic a period uses: `domain/clock.py` splits locating a window from pricing
it, so a clock that ends on a move and a clock that ends on today's date cannot
drift apart.

## Instalment plans

A plan is two tables: `instalment_plans` (one row per agreement, with the day it
was made, who made it and why) and `instalments` (one row per dated part, with
the amount and the day it was settled). The plan carries no total of its own: the
parts are the total, and they are written equal to the cent with the remainder on
the last one, so a plan always adds up to the balance it was agreed against.

A partial unique index on `instalment_plans.invoice_id`, filtered to the rows
that are not cancelled, allows one open plan per invoice at a time and lets a
cancelled one be replaced. Cancelling a plan stamps `cancelled_on` and `cancel_reason` and leaves
the parts in place, so the record of what was agreed survives the agreement
ending.

## The audit trail

`store/audit.py` writes one row per mutation with the actor, the action, the
entity and a JSON detail. The actor is attribution, not authentication: the CLI
trusts the `--actor` it is given. `SECURITY.md` states that limit plainly.

## Testing shape

- Pure arithmetic (`domain/numeric.py`, `money.py`, `dates.py`, `tariffs.py`,
  `containers.py`) is tested directly.
- Domain services are tested against a real SQLite file in `tmp_path`, seeded
  through the same services the CLI uses.
- The command surface is tested through `demurly.cli.main.main`, asserting text,
  JSON and exit statuses.
- `tests/test_hygiene.py` guards the tracked tree against notes, caches and
  secrets.
