# Demurly

Demurly keeps demurrage and detention billing for container equipment in one
ledger: the moves, the free time, the tiered per-diem price, the disputes and
the invoices that follow.

It is a single-file SQLite tool with a typed domain layer and a thin command
line, meant for a small shipping desk, freight forwarder or depot that bills
carrier charges by hand today.

## What it does

- **Equipment register** — containers validated against the ISO 6346 check
  digit, typed by ISO size code, tied to a carrier and an optional owner.
- **Bookings and moves** — discharge, gate-out, gate-in and empty-return moves
  with ordering rules and a container status that only moves forward through
  them.
- **Two clocks** — demurrage from discharge to gate-out, detention from gate-out
  to empty return, each priced from the tariff that covers the carrier, the
  equipment type and the charge kind.
- **Free time and tiers** — free days counted in calendar days or working days
  against a per-port holiday calendar, then progressive day tiers in integer
  cents.
- **Disputes** — a customer contests a period, a second person decides it, and
  an upheld waiver shrinks or removes the charge before it reaches an invoice.
- **Reports you can narrow** — ageing, overdue, unbilled, held credit and the
  receipt lists all take a customer or a floor, so a controller chasing one
  account reads one account.
- **A balance is what is still owed** — total less payments, less credit notes,
  less write-offs, and a withdrawn adjustment counts for nothing again; every
  report and the credit-limit gate read that one rule.
- **Invoices and settlement** — invoices built from closed periods, customer
  discounts, payment terms, credit limits, payments allocated oldest due first,
  credit notes, returned receipts, ageing and statements.
- **Receipts you can trace** — a payment shows the invoices it paid, what is still
  on account and any reversal; the list splits into the money still held and the
  money that bounced, and a deposit can be applied to the oldest open invoice
  without naming it.
- **Money held on account** — a deposit nobody applied is reported with its age,
  bucketed like the receivable ageing and named per customer, and the statement
  shows it beside what is owed rather than netting it off.
- **Negotiated rates** — a shipper's agreed free time and tiers price their own
  bookings over the carrier's published table, and each period records which
  table priced it.
- **Repricing before billing** — a period nobody has been invoiced for yet can be
  recomputed against the tariff in force now; once it is on an invoice or under
  an open dispute it stays put.
- **A second signature on given-up money** — the person who raised an invoice
  cannot write its balance off; the refusal is recorded, and a credit note, which
  says the charge was wrong, stays with the clerk who found the mistake.
- **Claim windows** — a customer's contract sets how long a charge may be raised
  in; a claim past its window is refused unless someone accepts it in writing,
  and `report time-bar` lists what is about to close and what is already barred.
- **VAT** — a customer carries a rate and a registration number, the tax is
  charged on the amount after discount, `report vat` gives the output tax per
  month and `export vat` writes the file an accountant files from.
- **Late payment interest** — `report interest` says what a delay is worth and
  `invoice interest` bills it as its own invoice, one line per late invoice, so
  interest never compounds and never hides inside a demurrage charge.
- **Bank reconciliation** — `import payments` takes a bank export as receipts,
  allocating each row the way a hand-keyed payment is, and refuses a bank line
  that is already in the ledger.
- **Backups, exports and audits** — a verified zip backup with a checksummed
  manifest, a restore that refuses a damaged file, a CSV export of periods for
  accounting, and an audit row on every mutation.
- **Operational logs** — one JSON line per command on stderr with the command,
  actor, status and duration, so a billing run can be explained afterwards.

## Quickstart

With Demurly installed, start with an empty directory.

```bash
demurly --db desk.db init
demurly --db desk.db location add --code NLRTM --name Rotterdam --kind port --country NL --actor setup
demurly --db desk.db carrier add --code MAEU --name "Maersk Line" --actor setup
demurly --db desk.db customer add --code ACME --name "Acme Trading" --terms 30 --actor setup
demurly --db desk.db type add --code 40HC --name "40ft high cube" --teu 2 --actor setup
demurly --db desk.db container add --number CSQU3054383 --type 40HC --carrier MAEU --actor setup
demurly --db desk.db booking open --code BKG-1 --customer ACME --carrier MAEU \
  --bl BL-1 --vessel "Maersk Sealand" --voyage 012W --opened 2026-01-01 --actor setup
demurly --db desk.db tariff add --carrier MAEU --type 40HC --kind demurrage \
  --free-days 5 --basis calendar \
  --tiers '[{"from_day":1,"to_day":5,"per_day_cents":1500},{"from_day":6,"to_day":10,"per_day_cents":3000},{"from_day":11,"per_day_cents":4500}]' \
  --actor setup
demurly --db desk.db move record --container CSQU3054383 --booking BKG-1 \
  --kind discharge --location NLRTM --on 2026-01-05 --actor gate
demurly --db desk.db move record --container CSQU3054383 --booking BKG-1 \
  --kind gate_out --location NLRTM --on 2026-01-12 --actor gate
demurly --db desk.db clock compute --container CSQU3054383 --booking BKG-1 --kind demurrage --actor desk
demurly --db desk.db invoice create --customer ACME --issued 2026-01-24 --actor billing
demurly --db desk.db move list --container CSQU3054383
demurly --db desk.db move correct --container CSQU3054383 --booking BKG-1 \
  --kind gate_out --on 2026-01-14 --reason "Gate ticket checked" --actor supervisor
demurly --db desk.db move list --container CSQU3054383
demurly --db desk.db invoice list
```

Seven days elapsed against five free days leaves two billable days at 15.00,
so the period prices at 30.00 and the invoice follows the customer's 30-day
terms. The gate ticket then shows 14 January. Nine elapsed days leave four
billable days at 15.00, or 60.00. The original 30.00 invoice stays on file.
A separate invoice asks for the extra 30.00 on the correction day. Gate-out
also starts detention. Its clock appears in the result even before it has
been computed.

Use `move list` to see the first entry and each correction. To correct it
again, use the same command with the verified date and reason. A reduction
creates a credit and puts any excess paid back on the receipt. Use
`payment show --id 1` to check receipt 1. Unbilled periods are repriced in
place, with any existing goodwill and dispute awards deducted in cents.

## The rules that matter

- **Money is integer cents.** A value with a fraction of a cent is refused, not
  rounded.
- **A running clock is not a zero charge.** Pricing a clock with no closing move
  refuses with `DEMU-2003`; it never bills zero for an unfinished period.
- **Free time that covers the whole window produces a `no_charge` period**, not
  an invoice line.
- **Disputes freeze periods.** A disputed period cannot be invoiced until a
  second person decides it, and the decider cannot be the opener.
- **Exit statuses are a contract.** `0` answered, `1` negative or partial
  answer, `2` unusable input or environment. Every refusal carries a stable code
  (`DEMU-1001` … `DEMU-2015`); `demurly doctor --codes` prints the catalogue.
- **A receipt is never deleted.** Money that arrived and bounced is two facts:
  `payment reverse` records the return, releases the invoices the receipt had
  settled, and changes ageing, overdue and statement figures from the return day.
- **A credit note settles without erasing.** `invoice credit` reduces what an
  invoice owes and cannot exceed the balance still open; the invoice itself and
  its lines stay as they were.
- **A document that was wrong is withdrawn, not deleted.** `invoice
  reverse-credit` and `invoice reverse-write-off` record the day and the reason
  and restore the balance on that day. A reversed credit restores its VAT on
  the same day. Writing off debt leaves output VAT alone.
- **Voiding says the invoice never was due.** The original invoice and VAT
  stay in their issue month. `invoice void` posts the opposite amounts today
  and lists any payments, credits and write-offs blocking it. A replacement
  for that clock dated before the void posts today. Use `move correct` for
  a wrong day, including on a paid bill.
- **The date belongs to the event.** A real receipt entered late belongs to
  its receipt day. Applying a deposit later changes the balance on the day
  it is applied. A correction uses the original terms and posts today.
  Interest has no VAT. Use `report monthly --month 2026-01` to see the
  separate movements, then `report vat --from 2026-01-01 --to 2026-01-31`
  to check the tax.
- **A clock keeps the price of the day it started.** `tariff revise` counts for
  clocks that start today or later, or from the day given with `--from`, which
  may lie ahead. A first day put right with `move correct` takes the price of the
  real day. To put a wrongly typed price right for older clocks, give the
  earlier day.
- **A move on the wrong booking is refused** with the booking the box is on.
  `move remove` takes back the newest move of a box when it was typed by mistake.
- **An old ledger upgrades on opening.** Back up the file first. To upgrade
  explicitly, run `demurly --db desk.db upgrade`. Check stderr for missing
  evidence. Keep the old backup if an earlier revision overwrote a tariff.

## Documentation

- [`docs/architecture.md`](docs/architecture.md) — layers, transaction model, why.
- [`docs/command-reference.md`](docs/command-reference.md) — every command and option.
- [`docs/credit-control.md`](docs/credit-control.md) — the weekly review, stopping an account, and where the figures turn up.
- [`docs/runbook.md`](docs/runbook.md) — the monthly billing run, backups, recovery.
- [`docs/data-and-egress.md`](docs/data-and-egress.md) — what is stored and what leaves the machine.
- [`SECURITY.md`](SECURITY.md) — the security surface and its honest limits.
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — local setup, gates and conventions.

## How a month is billed

1. **Import the moves.** `import moves --file moves.csv` takes the gate log; a bad
   row is reported by line and skipped, the rest land.
2. **Price the clocks.** `clock compute-booking --booking BKG-1` prices every
   container on the booking and lists the clocks it cannot price yet, with the
   refusal code that says why (usually a missing closing move).
3. **Check what the desk disagrees with.** `report disputes` lists the periods
   waiting for a decision; a dispute freezes the period until a second person
   decides it.
4. **Invoice.** `invoice create --customer ACME --issued 2026-01-31` takes every
   closed period, applies the customer's discount and terms, and refuses to
   exceed the credit limit. `invoice run --issued 2026-01-31 --interest-rate 18`
   does the same for every customer waiting and bills the interest they owe.
5. **Take the money.** `payment record` allocates a named invoice first and the
   rest oldest due first. A cheque that bounces is `payment reverse`, not a
   deletion.
6. **Close the month.** `report monthly --month 2026-01` writes the pack, which
   carries the month's output tax; `report vat --from 2026-01-01 --to 2026-01-31`
   gives the return and `export vat` writes it as CSV; `backup create` writes the
   verified archive.

## Troubleshooting

| What you see | What it means | What to do |
| --- | --- | --- |
| `DEMU-2003` on a clock | the clock has no closing move | record the gate-out or empty return, or leave it open |
| `DEMU-2005` | no tariff covers that carrier, type and kind | `tariff add`, or `tariff negotiate` for one customer |
| `DEMU-2007` on a payment | the invoice is void or already settled | check `invoice show`, then `payment reverse` if a receipt bounced |
| `DEMU-2010` | an undecided dispute blocks the period | `dispute decide` by a second person |
| `DEMU-2011` | the invoice would exceed the credit limit | take a payment first, or raise the limit deliberately |
| `DEMU-1012` | the ledger file is not there | `init --db PATH` |
| `DEMU-1015` on restore | the backup is newer than this build | upgrade the tool, then restore |

`demurly doctor --codes` prints the whole refusal catalogue with its exit status.

## Design decisions

- **Integer cents everywhere.** A fraction of a cent is refused, not rounded, so
  an invoice always adds up to its own lines.
- **A running clock is not a zero charge.** An unfinished clock refuses rather
  than billing nothing; silence about money is worse than a refusal.
- **Nothing is deleted.** A voided period, a reversed receipt and a retired
  negotiated tariff all stay in the ledger with the reason attached.
- **One transaction per command.** A refusal rolls back everything it wrote,
  including its audit row, so the ledger never records a change it did not make.
- **The ledger is a file.** No server, no background process, no network: a desk
  can copy it, back it up and reason about it.

## Health and supervision

`demurly health --db desk.db` answers a container or uptime probe with a short
payload and an exit code: `0` when the schema, SQLite integrity, invoice
arithmetic and tariff tables all check out, `1` when any of them does not. The
image's `HEALTHCHECK` runs exactly that command.

## Crash reporting (off by default)

Set `DEMURLY_SENTRY_DSN` and install the extra (`pip install 'demurly[sentry]'`)
to have an unexpected crash reported to that collector. Refusals are answers, not
crashes, and are never reported; ledger paths and amounts are scrubbed before a
report leaves. With the variable unset, nothing leaves the machine: the crash
is written to the local log instead, with the full traceback on the `crash`
line, so a run that died at 3am can still be explained from its log.

## Requirements

Python 3.10 or newer, SQLite (bundled with Python), and `click`. No network
access is used at runtime.

## Licence

MIT. See [`LICENSE`](LICENSE).
