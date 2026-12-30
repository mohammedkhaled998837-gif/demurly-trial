# Credit control

The desk gives a customer terms, a limit and a promise of when the money arrives.
This page is the loop that keeps those promises from becoming losses: what the
review says, what a stop does, and where the figures turn up without anyone
running a report.

## The weekly review

```bash
demurly report credit-review --as-of 2026-03-31
```

One line per account: what it owes, what it has promised, what is past sixty days,
the allowance its ageing supports, its days sales outstanding, and a verdict.

| Verdict | What it means | What the desk does |
| --- | --- | --- |
| `hold` | Over the credit limit, or stopped by hand | No new invoice until released |
| `watch` | Money past sixty days, or a quarter of the balance late | Call before the next booking |
| `ok` | Neither | Keep trading |

The command exits 1 when anything is on hold, so a morning script can stop on it.

One list at a time:

```bash
demurly report credit-review --only hold
demurly report credit-review --customer ACME
demurly export credit-review --as-of 2026-03-31 --only hold --file holds.csv
```

## The day's calls

```bash
demurly report call-list --as-of 2026-03-31 --limit 15
demurly export call-list --as-of 2026-03-31 --file calls.csv
```

Four reports each answer one question, and none of them says who to ring first.
The call list is the queue: one line per account, ranked by money **at risk**
rather than money owed, with the reason for the call.

| Reason | What the desk does |
| --- | --- |
| `stopped: decide whether to release` | Release it or say what has to happen first |
| `promise passed: ask for the date it went` | Someone gave a date and missed it |
| `dispute frozen: decide it` | Neither the overdue report nor the unbilled one shows this money |
| `over the limit: settle before the next booking` | Terms are already stretched |
| `money past sixty days: ask what is holding it` | Old money, no promise |
| `money past thirty days: confirm the payment run` | The ordinary chase |

The ranking is deliberate: a small balance past ninety days outranks a large one
ten days late, because the first is money that may never arrive. A broken promise
outranks both, because someone has already broken their word once.

`--min-amount` drops the small ones so a controller reads a page rather than the
whole book, and `--customer` answers for one account before a call.

## Stopping an account

A limit is arithmetic and refuses on its own. Some stops are not arithmetic: a
cheque bounced twice, a dispute is pending, a carrier asked for a pause. Those are
placed by hand and carry the reason, the day and what the account owed that day.

```bash
demurly credit hold --customer ACME --reason "cheque bounced twice" --actor credit-control
demurly credit holds                      # the register, newest first
demurly credit holds --stale 30           # the stops nobody has lifted in a month
demurly credit holds                      # with the age bands: 0-7, 8-30, 31-90, 90+
demurly credit release --customer ACME --reason "settled in full" --actor credit-control
demurly export credit-holds --stale 30 --file stops.csv
```

A stop is one at a time: a second hold on the same account is refused, because two
open stops give two people two different reasons to release and neither of them can
close the account alone. A lifted stop stays in the register with who lifted it and
why, so the history answers "who stopped this account and when did we let it go".

## What a stop actually stops

`invoice create` refuses a stopped account:

```
DEMU-2007: ACME is on credit hold since 2026-03-01: cheque bounced twice
```

A relationship can be worth the exposure, so the desk can bill anyway, out loud:

```bash
demurly invoice create --customer ACME --issued 2026-03-31 \
  --allow-held --hold-reason "carrier agreed to pay the arrears this week" --actor desk
```

The reason goes on the audit log as `invoice.hold_overridden`, so an invoice raised
against a stopped account is never a mystery later.

## The gaps the reports do not shout about

Two kinds of money sit on the book without looking late:

- **Part-paid invoices.** Money arrived and stopped short. Neither the overdue
  report (which reads a balance) nor the unbilled one (which reads a period) shows
  them as a problem, so `report shortfalls` lists them with the day the money last
  came in and how much of the gap a promise covers. The `uncovered` column is the
  part nobody has a plan for, and that is the number worth a call.

  ```bash
  demurly report shortfalls --as-of 2026-03-31 --min-days 30
  demurly export shortfalls --as-of 2026-03-31 --file gaps.csv
  ```

- **Frozen money.** A disputed period is neither billable nor overdue. `report
  held` shows it by customer and the call list carries it as a reason, because a
  dispute nobody decides is money that quietly leaves the book.

## Reading the book by segment

Terms and habits differ by trade: a carrier pays on a different rhythm from a
forwarder. A customer carries a segment, and the collection figure can be
measured per segment rather than per customer:

```bash
demurly customer update --code ACME --segment nvocc --actor setup
demurly report dso --as-of 2026-03-31 --by-segment
```

A book that collects in sixty days can still have one segment at a hundred. A
customer with no segment is reported as `unassigned` rather than dropped, so the
segments always add up to the book.

Every report that can be read per account can also be read per segment, and each
one answers a different question about a trade:

| Report | What the segment view says |
| --- | --- |
| `report segments` | The whole page: accounts, owed, late money, DSO, promised, stopped |
| `report ageing --by-segment` | Which bands the trade's money sits in |
| `report dso --by-segment` | How fast the trade pays |
| `report collections --by-segment` | Whether the trade's money arrives at all |
| `report exposure --by-segment` | How much room the trade has left |
| `report shortfalls --by-segment` | What it part-pays and leaves |
| `report promises --by-segment` | What it says it will pay, and misses |
| `report credit-review --by-segment` | How many of its accounts are stopped or on watch |
| `report vat --by-segment` | What tax the trade carries, and who has no VAT number |
| `report overdue --by-segment` | How much of the late money belongs to the trade |
| `report dunning --by-segment` | How many reminders or letters the trade is about to get |
| `report revenue --by-segment` | The trade's share of what was billed |
| `report unbilled --by-segment` | Work done for the trade and not yet invoiced |
| `report time-bar --by-segment` | Claim windows closing on the trade |
| `report write-offs --by-segment` | What the desk gave up on the trade |
| `report credits --by-segment` | Money the trade is holding on account |

`export segments` writes the first of those as CSV in the same order, and
`export credit-review --by-segment` writes the verdicts counted per trade.

## The terms a trade trades on

A desk that bills forwarders at thirty days and carriers at forty-five types the
same numbers on every new customer, and the one it mistypes is the one that ends
up with no claim window. The policy is that decision written down once per segment:

```bash
demurly credit policy --segment nvocc --terms 45 --credit-limit 500.00 --claim-window 21 --actor credit-control
demurly credit policies
demurly credit policy-remove --segment nvocc --actor credit-control
```

A new customer registered into that segment starts on those terms. Anything the
clerk typed wins over the policy, because a negotiated term is not a mistake.

Terms still drift one call at a time, so `report terms-drift` lists the accounts
that no longer match their trade's policy: a customer on sixty days inside a trade
that trades at thirty is either a deal somebody made or a typo nobody caught, and
the report is how the desk tells the two apart.

```bash
demurly report terms-drift --segment nvocc
demurly export terms-drift --file drift.csv
```

## Paying in parts

A customer who cannot pay forty thousand this month can often pay ten thousand
over four, and a desk that refuses the plan collects nothing while the invoice
ages towards a write-off. `plan open` writes the agreement down: the parts, the
dates, and what the customer said. The parts are equal to the cent and the last
one takes the remainder, so the schedule adds up to the balance rather than to a
rounded version of it.

The plan is not a promise and not a payment. Nothing moves in the ledger when a
plan is opened: the invoice still owes what it owed, the ageing still counts it
late, and the dunning run still sees it. What the plan adds is the answer to
"when will this be paid", which the register prints as one line per plan with the
next due date and how many parts are left.

Two refusals keep the register honest. A second plan on the same invoice is
refused, because two plans are two answers to the same question. Settling a part
twice is refused, because a second click that quietly does nothing is how the
same money gets recorded twice.

`report cheques --maturity` counts the drawer in bands by how soon each cheque can
be presented, because a bank run is planned by the week rather than cheque by
cheque, and `--by-bank` groups the same paper by the bank it has to be taken to.

`report cheque-bounces` counts the paper that came back, per customer and per
month. One return is a bad week; two from the same account in a quarter is a
decision about how that account pays from now on, and the desk can only make it if
the bounces are counted rather than remembered.

A cheque can clear for less than its face value: the bank takes its commission and
the customer's account covers the rest. `cheque clear --amount` records what
actually arrived and the cheque keeps a note of the shortfall, because a register
that says the full sum arrived loses the difference.

The call list reads the same fact the other way round: an account whose late money
is covered by a cheque in the drawer or by a plan still being kept is not the
first call of the day. Its reason becomes "confirm the cheque can be presented" or
"check the next part arrived", and the money it covers comes off its rank, because
ringing a customer to demand money the desk has already agreed to take in parts is
the call that teaches them the agreement meant nothing.

The exposure report counts a plan the same way: the parts still scheduled sit
beside the promise and come off the expected figure, because a plan is the desk's
own promise to take the money later.

A cheque that comes back is usually replaced rather than written off, and the
replacement is the same debt on a later date. `cheque replace` registers the new
paper and points the old cheque at it: the bounced one stays in the register so
the account still shows why it is a week late, and a second bounce is a
different conversation.

A cheque in the drawer counts the same way in the exposure report: `report
exposure` shows what each account has in cheques still held and takes it off the
expected figure, because paper the desk can present is not money but it is not
exposure either.

The forecast agrees with the plan too: `report cashflow --plans` puts each part in
the week it is due instead of dropping the whole invoice in the week the invoice
fell due, because a forecast that shows money arriving four weeks early is a
forecast a cashier plans against and loses.

`report plans-lost` is the other side of the register: the plans that were
cancelled, grouped by the reason recorded at the counter and by the month, with
what went unpaid. A desk that loses three plans a month to the same thing has a
pricing problem, not a collection problem.

A customer who misses a part and offers a smaller amount over a longer period is
renegotiating, not defaulting: `plan revise` cancels the old schedule and writes
the new one in the same move, so there is no window in which the invoice has no
plan and a dunning run chases somebody who is mid-conversation. The parts already
settled stay settled; the new schedule splits what is still owed.

Money settles the plan as it arrives. When a payment is recorded, the parts it
covers are stamped settled in the same transaction, in the order they fell due,
whole parts only: a part half covered stays open because the plan agreed to whole
parts, and a part paid but left unstamped would have the desk chasing a customer
who has already paid.

A customer on a plan reads the same thing on its statement: `statement` carries
the plans in force, what is left of each, and the plan id against the invoice it
covers, so the balance and the agreement are never two separate conversations.

`report instalments` is the register the controller reads: which plans are being
kept, which have slipped, and what the desk has agreed to collect in parts.
`plan cancel` puts an invoice back in the dunning run and keeps the reason.

The plan and the dunning run have to agree with each other or the desk sends a
letter the week after it shook hands. `report dunning` leaves out the invoices on
a plan whose parts are all still inside their dates, and prints what it left out
under `on_plan` with the next date it expects. A plan with a part past its date
stays in the run: the agreement stopped being kept the day the money did not
arrive. `--include-planned` puts every invoice back in the list for the
controller who wants one picture rather than the desk's working list.

## The dunning run

`report dunning` decides what the desk actually sends: `reminder`, `call`,
`letter`, or `escalate: letter and a stop`, from the age of the oldest unpaid
invoice. It is the step after the call list, and it exists so two people do not
chase the same customer in one week.

```bash
demurly report dunning --as-of 2026-03-31 --quiet-days 7
demurly export dunning --as-of 2026-03-31 --file letters.csv
```

`--quiet-days` drops anyone chased more recently than that, `--skip-stopped`
leaves out the accounts already stopped, and a stopped account stays in the run by
default because a stop is not a settlement.

## Where the figures turn up on their own

- **The month-end pack** carries the credit position: how many accounts are
  stopped, how many are on watch, and how much money is past sixty days. A month
  that closed with three stops in it says so in the pack instead of looking clean.
- **The metrics scrape** carries `credit_holds_open`, `credit_hold_oldest_days`,
  `credit_late_invoices` and `credit_late_cents`, so a dashboard pages on a stop
  the day it is placed rather than at the next review.
- **The call list** is the queue above, and `export call-list` keeps its order on
  paper, which is the only thing that makes a printed list useful.
- **The customer's statement** says the account is stopped, since when and why,
  dated to the statement's own day: a customer asking why an order was refused
  reads the reason rather than hearing it second hand.

## What this loop does not do

- It does not stop a payment being recorded: money arriving on a stopped account is
  the point, and receipts are never refused.
- It does not release a stop automatically when the balance clears. A person
  placed it and a person lifts it, and the register keeps both names.
