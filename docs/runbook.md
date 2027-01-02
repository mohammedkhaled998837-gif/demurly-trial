# Runbook

## Setting up a new desk

A fresh ledger knows nothing, and the monthly run below assumes the desk exists.
Run this once, in this order, before the first month:

```bash
demurly --db desk.db init
demurly --db desk.db import locations --file locations.csv --actor ops
demurly --db desk.db import carriers --file carriers.csv --actor ops
demurly --db desk.db type add --code 40HC --name "40 foot high cube" --teu 2 --actor ops
demurly --db desk.db import tariffs --file tariffs.csv --actor pricing
demurly --db desk.db import customers --file customers.csv --actor credit
demurly --db desk.db container add --number CSQU3054383 --type 40HC --carrier MAEU --actor ops
demurly --db desk.db import bookings --file bookings.csv --actor ops
```

The location file is `code,name,kind,country_code` with kind one of port, depot or
warehouse; the carrier file is `code,name`. The tariff file carries one rate card
per row - carrier, type, kind, free days, basis, and a tiers column of inline JSON quoted like any CSV field. The tier table
takes integer cents per day (`per_day_cents`), with `to_day` null for the
open-ended last tier. A moves import refuses every row until the
booking it names exists, which is why bookings are imported before the gate log.

## The monthly billing run

1. **Import the moves.** Export the terminal and depot gate logs as a CSV with
   the columns `container,booking,kind,location,occurred_on,note` and run:

   ```bash
   demurly --db desk.db import moves --file january.csv --actor "ops"
   ```

   The command exits `0` when every row landed and `1` when some rows were
   rejected; each rejection carries its line number and refusal code.

2. **Check for clocks still running.** Anything still discharged or gated out
   will not price, by design:

   ```bash
   demurly --db desk.db clock open
   ```

   Chase the missing gate-out or empty-return before billing; do not guess a
   closing date.

3. **Price the clocks.**

   ```bash
   demurly --db desk.db clock compute --container CSQU3054383 --booking BKG-1 --kind demurrage --actor desk
   demurly --db desk.db clock compute --container CSQU3054383 --booking BKG-1 --kind detention --actor desk
   ```

   A preview is available first with `clock preview`, which writes nothing.

4. **Settle disputes before invoicing.** A disputed period cannot be invoiced:

   ```bash
   demurly --db desk.db dispute list --status open
   demurly --db desk.db dispute decide --id 4 --decision upheld --decided 2026-02-02 --waiver 12.50 --actor supervisor
   ```

5. **Invoice and review.**

   ```bash
   demurly --db desk.db invoice create --customer ACME --issued 2026-02-01 --actor billing
   demurly --db desk.db invoice run --issued 2026-02-01 --interest --actor billing
   demurly --db desk.db report unbilled
   demurly --db desk.db report interest
   demurly --db desk.db statement --customer ACME --as-of 2026-03-01
   ```

   `invoice run --interest` raises the same invoices for every customer waiting
   and bills the interest each contract has accrued to that day; `report interest`
   then shows what is still unbilled, so a second run charges only the difference.
   Interest counts what is still owed on the day of the run. An invoice paid late but
   before the run carries none, so a desk that charges every late day runs it first.

6. **Produce the month-end pack and the VAT return.**

   ```bash
   demurly --db desk.db report monthly --month 2026-01
   demurly --db desk.db report vat --from 2026-01-01 --to 2026-01-31
   demurly --db desk.db export vat --from 2026-01-01 --to 2026-01-31 --file vat-2026-01.csv
   ```

   The pack carries the month's output tax; the return is the same figure with
   the invoice detail behind it, and the CSV is what the accountant files from.

7. **Post payments.**

   ```bash
   demurly --db desk.db payment record --customer ACME --received 2026-02-20 \
     --amount 30.00 --method bank_transfer --reference TRX-9912 --actor cashier
   ```

   Payments allocate oldest due date first. A payment larger than the
   outstanding balance is refused (`DEMU-2009`) unless `--allow-credit` keeps
   the rest on the customer's account. A
   bank export can be imported whole with `import payments --file bank.csv
   --actor cashier`: each row becomes a receipt, a row the ledger refuses is
   reported by line, and a bank reference already in the ledger is refused so the
   same statement imported twice cannot count the money twice.

## Health check

Run `demurly doctor` before and after a billing run. It recomputes invoice
arithmetic, checks allocation bounds, verifies that every charge period still
has the move that opened it, re-reads every tariff tier table and confirms the
audit trail covers the entities in use.

## Backup

```bash
demurly --db desk.db backup create --file backups/desk-2026-02-01.zip
```

The archive holds `ledger.db` and `manifest.json` with the SHA-256 of the
database, the schema version and the row counts. Restores are verified:

```bash
demurly restore --file backups/desk-2026-02-01.zip --db restored.db
```

The restore refuses a manifest mismatch, a checksum mismatch, a foreign-key
violation and any schema newer than the running build.

## Recovering from a mistake

- **Wrong day on a move.** `move list` gives its number, then
  `move correct --id ID --on DAY --reason REASON --actor CLERK`. The clock is
  priced again on the terms of the day it really started. An unbilled charge
  simply changes. A billed one, paid or not, gets the difference as its own
  supplement or credit note, dated today.
- **A move on the wrong box or booking.** `move remove` takes back the
  container's newest move, then record it where it belongs. A charge that rests on
  it has to be voided first, and an unpaid bill with it (`invoice void`).
- **A cheque came back after it cleared.** `payment reverse` on its receipt puts
  the bills back in the open and marks the cheque as returned.
- **A customer on the reminder list has money on account.** `payment settle
  --customer CODE --actor CLERK` puts it against what they owe before you call.
- **Wrong credit note or write-off.** `invoice reverse-credit` and
  `invoice reverse-write-off` withdraw the newest one on the invoice, recording
  the day and the reason; the document stays on the record and stops counting.
  Voiding an invoice is refused until everything hanging off it is withdrawn.
- **A month-end report for last month.** `report ageing`, `report overdue` and
  `report statement` take `--as-of`, and they read the ledger as it stood that
  day: payments, credit notes and write-offs made afterwards are left out.
- **Releasing a version.** `make release VERSION=x.y.z` is the only path a tag is
  written through; it refuses on a dirty tree, a version that disagrees with the
  CHANGELOG, a tag that already exists, a red gate, or fewer tests than the floor.
- **Wrong tariff.** `tariff revise` replaces the terms and audits the change.
  Periods already priced keep the amount they were computed with.
- **Wrong customer on a booking.** Close the booking, open a new one, and move
  the periods by voiding the invoice that claimed them.

## What the tool will not do

- It will not bill a clock with no closing move.
- It will not invoice a period under an open dispute.
- It will not accept a payment larger than the outstanding balance.
- It will not let the person who opened a dispute decide it.
- It will not round money to the nearest cent silently.

## Money held on account

`report credits` answers what customers are holding with the desk rather than
what they owe: every receipt with money not put against an invoice, how long it
has waited, the four ageing buckets, and one line per customer with their oldest
receipt. `--customer CODE` narrows it to one account and `--min-days N` to money
that has been sitting at least that long - the question a supervisor asks when a
deposit has been on the books for a quarter. The statement shows the same figure
as `credit_held`, so the two never disagree.

## Applying a deposit

`payment apply --id N` puts held credit on the customer's oldest open invoice,
which is the rule the allocator follows when a payment arrives; naming one with
`--invoice` still works when a clerk knows exactly which charge the money is for.
A customer with nothing open is refused with the payment number in the message,
so the clerk knows which receipt to look at. `payment list --unapplied` is the
list to work from, and `report credits` says how long each one has waited.

## Answering "where did this payment go"

`payment show --id N` prints the receipt with every allocation and its invoice
number, the part still on account, and the reversal with its date and reason when
one exists. It is the same read `payment list --unapplied` starts from, so the two
never disagree about how much of a receipt is still free.

## Proving a clean install

`python3 scripts/fresh_install.py` builds a virtual environment in a temporary
directory, installs the package with every optional extra and runs the whole
suite inside it. Run it before a release that touches dependencies or packaging:
a gate in the working tree can pass on an environment somebody built by hand,
and the failure then lands on the user. CI runs the same script on every batch.

## When an adjustment is withdrawn

A credit note or a write-off is withdrawn, never deleted: the row keeps its
amount and gains a `reversed_on` day. Every figure that reads those tables must
honour that day - the customer balance, the credit limit, the ageing, the
statement and the VAT return all do, and `tests/test_adjustment_filters.py`
fails any new query that sums them without it. If a balance looks lower than the
invoices say, check whether a credit note on the account was withdrawn.

## The two halves of the receipt list

`payment list --unapplied` is the money the desk still holds and has to place;
`payment list --reversed` is the money that came back, with the day and the
reason. A balance that looks wrong is usually one of these two lists: a receipt
nobody applied, or one that bounced and was never followed up.

## Ageing one customer

`report ageing --customer CODE` answers the same question as the whole-book
ageing for one account, with the same buckets (`--buckets 15,45,90` when the
contract chases differently) and the same total line. Use it when a customer
calls; use the unfiltered report when the month is closed.

## The three customer filters

`report ageing`, `report overdue` and `report unbilled` each take `--customer`
and each says which customer they answered for. They are the three questions a
controller asks in order: what is late, what is late and unpaid, and what has not
been billed at all.
