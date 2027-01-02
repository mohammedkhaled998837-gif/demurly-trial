# Command reference

Every command takes `--db PATH` (or the `DEMURLY_DB` environment variable) and
accepts `--json` for machine-readable output. Mutating commands require
`--actor NAME`, which is written into the audit trail.

Exit statuses: `0` answered, `1` negative or partial answer, `2` unusable input
or environment. Refusals print `error DEMU-XXXX: detail` on stderr, or
`{"error": {...}}` with `--json`.

## Setup

| Command | What it does |
| --- | --- |
| `init` | Create a new ledger at `--db`. Refuses an existing file. |
| `upgrade` | Apply outstanding migrations to the ledger at `--db`. Opening an older ledger also upgrades it and prints the command. Missing historical dates are reported on stderr. |
| `health` | — supervisor healthcheck, exit 1 when degraded |
| `doctor` | Run the structural checks; exits 1 when any fails. |
| `doctor --codes` | Print the refusal catalogue. |

## Places and parties

| Command | Options |
| --- | --- |
| `location add` | `--code --name --kind port\|depot\|warehouse [--country] --actor` |
| `location list` | `[--kind]` |
| `location holiday add` | `--location --day --name --actor` |
| `location holiday import` | `--location --file CSV(day,name) --actor` |
| `location holiday list` | `--location` |
| `carrier add` | `--code --name --actor` |
| `carrier list` | |
| `customer add` | `--code --name [--email] [--terms N] [--discount-bp N] [--credit-limit AMOUNT] [--vat-rate PCT] [--vat-number ID] [--interest-rate PCT] [--interest-grace-days N] [--claim-window N] [--segment LABEL] --actor` |
| `customer update` | `--code [--name] [--email] [--terms N] [--discount-bp N] [--credit-limit AMOUNT] [--vat-rate PCT] [--vat-number ID] [--interest-rate PCT] [--segment LABEL] [--active\|--inactive] --actor` |
| `customer list` | `[--all]` |
| `customer credit-check` | `--code CODE --amount AMOUNT` — exits 1 when the amount is over the limit |
| `customer retire` | `--code CODE --reason TEXT --actor` — take a customer off the book; refused while anything of theirs is still open |
| `customer limit` | `--code CODE --amount AMOUNT --reason TEXT --actor` — move a credit limit, with the reason recorded and audited |
| `customer page` | `--code CODE [--as-of DATE]` — the account on one page: exposure, ageing, plans, cheques, shortfalls and any hold |

## Equipment and bookings

| Command | Options |
| --- | --- |
| `type add` | `--code --name --teu N --actor` |
| `type list` | |
| `container add` | `--number --type --carrier [--owner] --actor` |
| `container list` | `[--status] [--carrier]` |
| `container show` | `--number` (prints the move history) |
| `container retire` | `--number --reason --actor` |
| `booking open` | `--code --customer --carrier --bl --vessel --voyage --opened --actor` |
| `booking close` | `--code --closed [--force] --actor` |
| `booking list` | `[--status] [--customer]` |
| `booking show` | `--code` (moves and periods) |
| `booking free-days` | `--code --kind --days N --reason --actor` — negotiated free-time adjustment; prints the commands that put right each clock priced before it |

## Moves

| Command | Options |
| --- | --- |
| `move record` | `--container --booking --kind discharge\|gate_out\|gate_in\|empty_return --location --on --actor [--note]` |
| `move correct` | `--id N --on DATE --reason TEXT --actor WHO` or replace `--id N` with `--container NUMBER --booking CODE --kind KIND` |
| `move remove` | `--id N --reason TEXT --actor WHO` — take back a container's newest move, typed on the wrong box or booking |
| `move list` | `[--container] [--booking] [--limit N]` |

A move must fit the container's current state and may not be dated before the
previous move of the same container. It goes on the booking the container was
discharged on. A returned container starts again with a discharge on a new booking.
Use `move list` for the original clerk, day and subsequent changes. Corrections cannot cross another move.
Discharge affects demurrage, empty return affects detention and gate-out
affects both. Gate-in has no price boundary. Open disputes need a decision first.

A correction recalculates existing periods with their saved price and preserves
the amounts waived and dispute decisions. For a billed period it posts only
the difference today at the bill's discount and VAT, even after payment, a
hold or closure. An increase creates a supplementary invoice. A decrease
creates credit notes and releases excess payments to held credit. Use
`payment apply` to allocate that money. Correct the move again to amend a
correction. Use `clock compute` for a clock that has never been priced.

## Tariffs and clocks

| Command | Options |
| --- | --- |
| `tariff add` | `--carrier --type --kind demurrage\|detention --free-days N --basis calendar\|working (--tiers JSON \| --tiers-file PATH) --actor` |
| `tariff revise` | same options and `[--from DATE]`; new terms for the clocks that start on that day or later, today if left out |
| `tariff negotiate` | `--customer --type --kind --free-days --basis (--tiers \| --tiers-file) [--from DATE] --actor` — every unbilled clock, or only those that start on that day or later |
| `tariff renegotiate` | same options; new terms for the clocks that start from `--from`, today if left out |
| `tariff retire` | `--customer --type --kind [--from DATE] --actor` — the published terms count again from that day, today if left out |
| `tariff negotiated` | `[--all]` — the price in force per customer and the ones agreed ahead, with their days |
| `tariff list` | `[--all]` — the price in force and the ones agreed ahead, with their days |
| `clock preview` | `--container --booking --kind` (prices without writing) |
| `clock compute` | `--container --booking --kind --actor` |
| `clock compute-booking` | `--booking --actor` — prices every clock on the booking, exits 1 if any is skipped |
| `clock list` | `[--status] [--customer] [--booking] [--from DATE] [--to DATE]` |
| `clock show` | `--period ID` — the period with the tariff terms behind it |
| `clock stop` | `--container --booking --kind --from --to --reason --actor` |
| `clock stops` | `--container --booking --kind` |
| `clock waive` | `--id PERIOD --on DATE --amount --reason --actor` — goodwill before invoicing |
| `clock reprice` | `--id PERIOD --actor` — recompute an uninvoiced, undisputed period on the terms of the day its clock started |
| `clock open` | containers whose clock is still running |
| `clock void` | `--period ID --reason --actor` |

Tier table format:

```json
[
  {"from_day": 1, "to_day": 5, "per_day_cents": 1500},
  {"from_day": 6, "to_day": 10, "per_day_cents": 3000},
  {"from_day": 11, "to_day": null, "per_day_cents": 4500}
]
```

Tiers must start at day 1 and stay contiguous; only the last may be open-ended.

## Disputes

| Command | Options |
| --- | --- |
| `dispute open` | `--period ID --opened DATE --reason TEXT [--respond-by DATE] --actor` |
| `dispute decide` | `--id N --decision upheld\|rejected\|withdrawn --decided DATE [--waiver AMOUNT] [--note TEXT] --actor` |
| `dispute extend` | `--id N --to DATE [--note TEXT] --actor` — move a promised decision date later |
| `dispute reopen` | `--id N --reason TEXT [--on DATE] --actor` — put a withdrawn dispute back in the queue and freeze its period again |
| `dispute list` | `[--status] [--customer CODE] [--min-days N]` |

## Invoices and payments

| Command | Options |
| --- | --- |
| `invoice create` | `--customer --issued DATE [--number TEXT] [--period N] [--accept-time-barred --time-bar-reason TEXT] [--allow-held --hold-reason TEXT] --actor` |
| `invoice interest` | `[--preview] [--rate PERCENT] [--as-of DATE] [--customer CODE] --actor` — bill the accrued interest, at the customer's rate and grace unless given; `--preview` shows the figure without raising an invoice |
| `invoice preview` | `--customer --issued DATE` — prices the invoice, writes nothing |
| `invoice show` | `--number` |
| `invoice list` | `[--status S] [--customer CODE] [--kind charges\|interest] [--min-amount AMOUNT]` |
| `invoice run` | `--issued DATE [--customer CODE] [--interest] [--interest-rate PCT] --actor` — invoice everyone with periods waiting, and bill accrued interest |
| `invoice credit` | `--number --issued DATE --amount AMOUNT --reason TEXT --actor [--again]` — a credit note; `--again` allows a second one with the same day, amount and reason |
| `invoice write-off` | `--number --written-on DATE --amount --reason --actor` — a balance given up, by someone other than the person who raised the invoice |
| `invoice reverse-credit` | `--number --reversed-on DATE --reason TEXT --actor` — withdraw the newest credit note, keeping it on the record |
| `invoice reverse-write-off` | `--number --reversed-on DATE --reason TEXT --actor` — withdraw the newest write-off |
| `invoice void` | `--number --reason TEXT --actor` — refused while a payment, credit note or write-off still hangs off the invoice |
| `payment unapply` | `--id PAYMENT --invoice NUMBER --reason TEXT --actor` — take one receipt off one invoice, leaving the money with the customer |
| `payment apply` | `--id PAYMENT [--invoice NUMBER] [--amount] --actor` — apply held credit; omit the invoice to pay the oldest open one |
| `payment settle` | `[--customer CODE \| --all] --actor [--dry-run]` — apply held credits to open invoices |
| `promise extend` | `--id N --to DATE --reason TEXT --actor` — move a promise later, keeping the fact that it moved |
| `promise add` | `--invoice NUMBER --on DATE --amount AMOUNT [--note TEXT] --actor` |
| `credit hold` | `--customer CODE --reason TEXT [--on DATE] --actor WHO` — stop an account until someone lifts it |
| `credit release` | `--customer CODE [--reason TEXT] [--on DATE] --actor WHO` — lift the standing hold |
| `credit holds` | `[--customer CODE] [--all] [--stale DAYS]` — the hold register, newest first, with how long each stop has stood |
| `credit policy` | `--segment LABEL [--terms N] [--credit-limit AMOUNT] [--claim-window N] --actor WHO` — write down the terms a segment trades on |
| `credit policies` | — the terms each segment trades on |
| `credit policy-remove` | `--segment LABEL --actor WHO` — drop a segment's policy |
| `cheque add` | `--customer CODE --reference TEXT --amount AMOUNT --due-on DATE [--received-on DATE] [--bank TEXT] [--note TEXT] --actor WHO` — write a post-dated cheque into the drawer |
| `cheque clear` | `--id N [--on DATE] [--invoice NUMBER] [--amount AMOUNT] --actor WHO` — record that it cleared, and the money with it; a lesser amount is what the bank actually released |
| `cheque bounce` | `--id N --reason TEXT [--on DATE] --actor WHO` — record that it came back unpaid; one that had cleared goes back through `payment reverse` |
| `cheque redeposit` | `--id N --due-on DATE [--reason TEXT] [--on DATE] --actor` — present a returned cheque again, keeping the return in its note |
| `cheque replace` | `--id N --reference TEXT --due-on DATE [--received-on DATE] [--amount AMOUNT] [--bank TEXT] [--note TEXT] --actor WHO` — record the cheque given in place of one that came back |
| `cheque cancel` | `--id N --reason TEXT [--on DATE] --actor WHO` — record a cheque handed back |
| `cheque list` | `[--customer CODE] [--status held\|cleared\|bounced\|cancelled] [--due-within N] [--by-month]` — the drawer, soonest due first |
| `plan open` | `--invoice NUMBER --parts N --first-due DATE [--interval N] [--note TEXT] --actor WHO` — split what an invoice still owes into equal dated parts |
| `plan pause` | `--plan N --days N --reason TEXT [--on DATE] --actor` — move what is left of a plan later, leaving the parts already paid where they were |
| `plan revise` | `--plan N --parts N --first-due DATE [--interval N] [--on DATE] [--note TEXT] --actor WHO` — replace a plan with a new schedule for the same debt |
| `plan settle` | `--instalment N [--on DATE] --actor WHO` — record one part of a plan as paid |
| `plan cancel` | `--plan N --reason TEXT [--on DATE] --actor WHO` — cancel a plan and put the invoice back in the dunning run |
| `plan show` | `--plan N [--as-of DATE]` — one plan with its parts, what is paid and what is late |
| `plan list` | `[--customer CODE] [--all]` — the plan register, soonest due first |
| `promise list` | `[--customer CODE] [--all] [--overdue] [--due-within N]` |
| `promise keep` | `--id N --on DATE --actor` |
| `promise chase` | `--id N --on DATE --channel call\|email\|letter\|whatsapp\|visit [--note TEXT] [--next DATE] --actor WHO` — record a chase against a standing promise |
| `promise chases` | `[--id N] [--customer CODE] [--since DATE] [--as-of DATE]` — the chase log, newest first |
| `promise follow-ups` | `[--customer CODE] [--as-of DATE] [--include-future]` — the chase follow-ups that have come due, soonest first |
| `promise break` | `--id N --on DATE --reason TEXT --actor` |
| `payment record` | `--customer --received DATE --amount AMOUNT --method bank_transfer\|card\|cash\|credit --reference TEXT [--invoice NUMBER] [--allow-credit] --actor` |
| `payment reverse` | `--id --reversed-on --reason --actor` — the bills are open again, and a cleared cheque behind it counts as returned |
| `payment show` | `--id PAYMENT` — the receipt with its allocations, what is left, and any reversal |
| `payment list` | `[--customer CODE] [--unapplied] [--reversed] [--min-amount AMOUNT]` |

## Reports

Dates are inclusive UTC calendar days. A reversed `--from` / `--to` range is
an error. A receipt, allocation, release, credit, write-off, reversal, cheque
outcome, waiver or settlement belongs to its own day. Actual events cannot
be future dated. Promises, due dates, plans and previews can be in the future.
`invoice void`, `payment apply` and `payment unapply` post today. A replacement
for a voided charge cannot move the replacement into the original month.
`invoice run` checks holds on the issue date and takes only periods that have ended. Interest invoices carry zero VAT. A replacement posts on its own day
and keeps the original accrual cutoff. Repeating that interest run is refused.
`report unbilled` and `report unbilled-age` deduct goodwill and dispute awards
before showing the amount ready to invoice.

`statement`, `report statements`, dated reports and their exports use the
specified cutoff. A statement window also shows the dated movements.
For `export statement` with a window, the extra CSV columns `event`,
`event_on`, `movement` and `movement_vat` cover activity outside the invoice
rows, including credits on earlier bills. `export pack` has a movements
section. A dispute is counted at opening and its waiver at decision.
`report monthly` and `export pack` use month-end balances. `report revenue`,
`report vat` and `export vat` include signed voids and credits on their posting
days. A write-off changes the balance without reversing output tax.
`report collections` and `report payment-methods` count cash received and
returned. `report roll-forward` uses the amount applied to invoices.
`report cheque-flow` counts receipts and outcomes in their separate months,
with paper still held carried forward. `report cheque-status-mix` shows the
receipt month's closing status. A return keeps its reason and original
due date even after a redeposit. A reversed receipt reopens the instalments
it settled. Use `plan show --plan N --as-of DATE` to check a previous day.

A receipt reference is unique per customer while it stands. A replacement
can reuse it from the return day. A receipt predating a bill is held through
the day before issue. `clock show` uses the terms stored at computation.
`report invoice-terms-mix` and `report terms-mismatch` use the terms at issue.
A linked correction is amended through `move correct`. Ordinary credit notes
and write-offs still use their respective reversal commands.


| Command | Options |
| --- | --- |
| `report ageing` | `[--as-of DATE] [--buckets 30,60,90] [--customer CODE] [--min-amount AMOUNT] [--by-segment]` — with the allowance the buckets support |
| `report overdue` | `[--as-of DATE] [--customer CODE] [--min-days N] [--min-amount AMOUNT] [--by-segment]` — exits 1 when anything is overdue |
| `report monthly` | `--month YYYY-MM` — the month-end pack; a charge belongs to the month its clock closed |
| `report metrics` | counters in the Prometheus text exposition format |
| `report late-vs-terms` | `[--as-of DATE] [--customer CODE] [--min-days N] [--by-segment]` — outstanding money measured against each account's own payment terms |
| `report unpriced` | `[--as-of DATE] [--stale-days N] [--customer CODE] [--by-carrier] [--by-month]` — cycles that finished with no charge, and boxes nobody has moved in weeks |
| `report drawer` | `[--as-of DATE] [--customer CODE] [--by-bank] [--by-month]` — the drawer as one position: what is held, what can be presented this week, what is past its date and how concentrated it is |
| `report dormant` | `[--as-of DATE] [--quiet-days N] [--customer CODE] [--by-segment] [--by-month]` — accounts with no bill for a while, split by whether they still owe |
| `report charge-mix` | `[--since DATE] [--customer CODE] [--by-segment]` — the billed money by charge kind, month by month, with each kind's share |
| `report stalled` | `[--as-of DATE] [--customer CODE] [--quiet-days N] [--min-amount AMOUNT] [--by-month] [--by-segment]` — part-paid invoices nothing has been paid against for a while |
| `report hold-history` | `[--as-of DATE] [--customer CODE] [--by-reason] [--by-segment] [--by-month] [--by-releaser]` — every stop placed, how many days it stood, who lifted it and which stops were lifted within a week |
| `report risk` | `[--as-of DATE] [--watch] [--by-segment] [--top N]` — one score per account from late money, age, returned cheques, broken promises and limit use, with the reason that drove it |
| `report roll-forward` | `[--as-of DATE] [--months N] [--customer CODE]` — the receivables bridge: opening, billed, collected, given up and closing, with the difference against the ledger |
| `report statements` | `[--as-of DATE] [--from DATE] [--to DATE] [--customer CODE] [--all]` — the month-end statement set, one per account with something to say, with the total and who has no address |
| `report worklist` | `[--as-of DATE] [--customer CODE] [--within N] [--by-segment]` — the desk's day: promises late, chases scheduled, paper to present, answers due and plan parts, in one list |
| `report chase-effect` | `[--since DATE] [--customer CODE] [--by-customer] [--by-month]` — chases by channel and by caller, scored by what the promise did next |
| `report plan-slippage` | `[--as-of DATE] [--customer CODE] [--by-month]` — paid parts by how late they arrived, with what is still late today counted apart |
| `report container-turn` | `[--customer CODE] [--since DATE] [--by-month] [--by-segment]` — discharge to empty return against the free time, per account and per carrier, with open cycles and bookings whose boxes have not arrived counted apart |
| `report clock-stops` | `[--since DATE] [--min-days N] [--by-carrier] [--by-month]` — stopped clock days by reason, account and the person who recorded them |
| `report stop-overlaps` | pairs of stops on one clock whose days run into each other, with the days counted twice |
| `report billing-lag` | `[--customer CODE] [--min-days N] [--by-month]` — the days between a clock closing and the invoice that bills it, with unbilled periods shown as waiting |
| `report carrier-scorecard` | `[--since DATE]` — per carrier: bookings, billable days, what was billed, free days granted, disputes and what they gave back |
| `report limit-history` | `[--customer CODE] [--limit N] [--by-month]` — every recorded credit-limit change, with who made it and why |
| `report dispute-outcomes` | `[--since DATE] [--customer CODE] [--by-actor] [--by-carrier] [--by-month]` — decided disputes by outcome, the money at stake, what was waived and the average days to decide |
| `report payment-methods` | `[--as-of DATE] [--months N] [--customer CODE] [--by-customer] [--by-segment]` — how the money arrived each month, per method and its share, returns subtracted on the return day |
| `report free-day-drift` | `[--since DATE] [--min-days N] [--by-customer] [--by-month] [--by-recorder]` — free days granted past the tariff, by carrier and by reason, with what the days would have earned |
| `report cheque-flow` | `[--since DATE] [--by-bank] [--by-customer] [--customer CODE]` — the drawer month by month: paper taken, cleared, bounced, still held and the average clearing days |
| `report promise-extensions` | `[--min-extensions N] [--by-month]` — promises that moved, how often, who moved them and how each one ended |
| `report cheque-redeposits` | `[--min-redeposits N] [--by-month]` — cheques the bank returned and the desk presented again, with the money still held on them |
| `report dispute-ageing` | `[--as-of DATE] [--customer CODE] [--by-month]` — open disputes by the days they have stood, in the same bands as the receivable ageing |
| `report unbilled-age` | `[--as-of DATE] [--customer CODE] [--min-amount AMOUNT] [--by-carrier]` — closed clocks still waiting for an invoice, by how long they have waited |
| `report limit-breaches` | `[--customer CODE]` — every invoice that took an account past its credit limit on the day it went out |
| `report promise-breaks` | `[--by-month]` — broken promises by the reason the customer gave, with the money behind each reason |
| `report cheque-returns` | `[--by-month]` — returned cheques by the reason the bank gave, with the money and the bank behind each answer |
| `report tariff-gaps` | — carrier and box combinations on live bookings with no active tariff, so a clock that cannot be priced is named before it closes |
| `report credit-note-reasons` | `[--by-month]` — credit notes by the reason written on them, with reversed notes left out |
| `report turn-outliers` | `[--factor N]` — closed cycles whose turn is more than the given multiple of the book's median, with the median shown |
| `report write-off-ageing` | `[--by-month]` — the money given up by the age of the bill on the day it was given up, with the early share named |
| `report unchased-breaks` | `[--as-of DATE] [--by-month]` — broken promises the desk never chased, with how long the silence has lasted |
| `report stop-backdating` | — stops that start before the discharge they sit on, with the days they grant that the clock never ran |
| `report hold-billing` | — invoices raised while the account was on credit hold, with the hold that was broken |
| `report promise-lateness` | `[--by-month]` — promises the customer did keep, counted by how late the money arrived |
| `report late-claims` | `[--by-month]` — disputes opened after the claim window had closed, with the days past the window |
| `report plan-shortfall` | — agreed plans whose parts add up to less than the invoice they were made for |
| `report zero-billed` | — closed clocks with billable days and no money on them, which is a tariff missing its tier |
| `report cheque-unpresented` | `[--as-of DATE] [--grace-days N]` — held cheques whose due day has passed, with the days the desk sat on them |
| `report cheque-clearing` | — cleared cheques by the days between the day due and the day paid, per bank |
| `report tariff-zero-rates` | — active tariffs with a tier that prices a day at nothing |
| `report free-day-overrun` | — periods granted more free days than the box sat for, with the extra days named |
| `report duplicate-promises` | — invoices carrying more than one promise that is still standing, with who took each |
| `report write-off-recovery` | — credit notes and receipts landing on a bill that was already written off |
| `report turn-drift` | `[--as-of DATE] [--days N]` — turn days per carrier this window against the one before it |
| `report terms-mismatch` | — invoices whose due day is not the issue day plus the terms saved on that bill |
| `report stale-tariffs` | `[--as-of DATE] [--days N]` — active tariffs untouched for longer than the given age |
| `report promise-coverage` | `[--as-of DATE] [--days N]` — promises coming due with no chase booked against them |
| `report promise-band-mix` | — broken promises by how long the customer had asked for, and by month |
| `report limit-headroom` | — accounts sorted by how little room is left under their credit limit |
| `report hold-ageing` | `[--as-of DATE]` — the credit stops still standing, by how long they have stood |
| `report far-out-promises` | `[--as-of DATE] [--days N]` — standing promises dated further out than the desk's patience |
| `report invoice-outliers` | `[--factor N]` — invoices more than the given multiple of the book's median invoice |
| `report free-day-spread` | — active tariffs with their free days against the median for the kind |
| `report claim-window-usage` | — disputes by how many days after the clock closed they were opened, against the window they were given |
| `report promise-takers` | — promises per person who took them, with the share that held |
| `report tariff-usage` | — which tariffs actually price the book |
| `report revenue-concentration` | — how much of the book a handful of accounts carries |
| `report cheque-lag` | — how far ahead of its due day each cheque was written |
| `report free-day-cost` | — what the free days on each kind of clock are worth |
| `report hold-reasons` | — why accounts were stopped, and how long each reason kept them stopped |
| `report dispute-recovery` | — the disputed money by how the argument ended, with what was given up |
| `report invoice-size-mix` | — the book counted in bands by the size of its bills |
| `report customer-scorecard` | — every account with what it was billed, what is due and what it promised |
| `report cheque-bank-mix` | — which banks the paper comes from, and which of it bounces |
| `report write-off-reasons` | — the reasons balances were given up, with what each cost |
| `report waiver-reasons` | — the reasons the desk gave money away, with what each cost |
| `report stop-reasons` | — the reasons the clock was stopped, with the days each one took |
| `report time-bar` | `[--as-of DATE] [--customer CODE] [--closing-within N] [--by-segment]` — unbilled periods against each customer's claim window |
| `report held` | `[--as-of DATE] [--customer CODE] [--min-days N] [--min-amount AMOUNT] [--since DATE] [--top N]` — money open disputes keep off the ledger, per customer |
| `report accrual` | `[--as-of DATE] [--customer CODE] [--kind demurrage\|detention] [--min-amount AMOUNT] [--min-days N] [--by-customer] [--by-type] [--by-booking] [--by-carrier]` — what the equipment still out is costing if it came back today |
| `report cashflow` | `[--as-of DATE] [--customer CODE] [--weeks N] [--promises] [--plans] [--cheques]` — money falling due, week by week |
| `report promises` | `[--as-of DATE] [--customer CODE] [--due-within N] [--late-only] [--min-age N] [--by-segment]` — what was promised, what is late, what nobody has chased, and how often it held |
| `report dso` | `[--as-of DATE] [--customer CODE] [--days N] [--trend N] [--by-segment] [--top N]` — days sales outstanding, per customer, per segment, or month by month |
| `report collections` | `[--as-of DATE] [--customer CODE] [--months N] [--by-customer|--by-segment] [--top N]` — billed against collected, month by month or per customer |
| `report provision` | `[--as-of DATE] [--customer CODE] [--rates R1,R2,R3,R4] [--min-amount AMOUNT] [--by-segment]` — the doubtful-debt allowance by ageing bucket; a bill not due yet counts in the first one |
| `report credit-review` | `[--as-of DATE] [--customer CODE] [--only hold\|watch\|ok] [--by-segment]` — owed, promised, late, provided and a verdict per account, or the verdicts counted per segment; exits 1 on a hold |
| `report call-list` | `[--as-of DATE] [--customer CODE] [--limit N] [--min-amount AMOUNT] [--by-segment]` — the accounts worth a call today, ranked by money at risk |
| `report dunning` | `[--as-of DATE] [--customer CODE] [--min-days N] [--quiet-days N] [--skip-stopped] [--by-segment]` — who gets a reminder, a letter or a stop, worst first, with the money each already has on account |
| `report cheque-bounces` | `[--since DATE] [--min-count N] [--by-reason] [--by-bank]` — the cheques that came back, per customer and per month |
| `report cheques` | `[--as-of DATE] [--customer CODE] [--status STATE] [--due-within N] [--by-bank] [--maturity] [--by-customer]` — the drawer: held, due this week, overdue and bounced |
| `report plans-lost` | `[--since DATE] [--top N] [--by-customer] [--by-actor]` — the plans that were cancelled, by reason and by month, with what went unpaid |
| `report instalments` | `[--as-of DATE] [--customer CODE] [--all] [--slipped] [--by-customer] [--due-within N] [--by-segment]` — the plans in force: what is due next, what is paid, what slipped |
| `report terms-drift` | `[--segment LABEL] [--customer CODE]` — customers whose terms, limit or claim window differ from the trade's policy |
| `report shortfalls` | `[--as-of DATE] [--customer CODE] [--min-amount AMOUNT] [--min-days N] [--by-segment]` — invoices the money did not finish paying, biggest gap first |
| `report segments` | `[--as-of DATE] [--days N] [--min-accounts N]` — what each segment owes, how late it is, how fast it pays and how much of it is stopped |
| `report unbilled` | `[--customer CODE] [--min-amount AMOUNT] [--by-segment] [--by-kind]` |
| `report revenue` | `[--customer CODE] [--from DATE] [--to DATE] [--by-kind] [--by-carrier] [--by-segment]` |
| `report exposure` | `[--customer CODE] [--over-limit] [--by-segment]` — outstanding, promised and expected money against each credit limit, or the headroom left in each segment |
| `report vat` | `--from DATE --to DATE [--by-customer\|--by-segment]` — output VAT per month, per customer, or per segment |
| `report interest` | `[--rate PERCENT] [--as-of DATE] [--customer CODE] [--by-customer]` — interest on overdue balances, at each contract's rate unless one is given |
| `report write-offs` | `[--customer CODE] [--from DATE] [--to DATE] [--by-segment] [--by-reason] [--by-month] [--by-actor]` — balances given up, with reasons, or per segment |
| `report disputes` | `[--as-of DATE] [--customer CODE] [--due-within N]` — with the open ones aged in bands |
| `report operations` | `[--as-of DATE]` |
| `report utilisation` | equipment days and TEU-days per carrier |
| `report credits` | `[--as-of DATE] [--customer CODE] [--min-days N] [--min-amount AMOUNT] [--by-segment] [--by-method]` — receipts holding money not yet put against an invoice, or per segment or method |
| `report dispute-decision-lag` | — how long each decider takes to close an argument |
| `report audit-activity` | — what each person did, month by month, from the audit trail |
| `report free-day-by-customer` | — who is getting the free time, and how far off the book they are |
| `report line-count-mix` | — how many lines a bill carries, and where the money sits |
| `report stop-share-of-clock` | — how much of each clock the stops took off the bill |
| `report partial-payers` | — the bills that came in more than one payment |
| `report clock-stops-by-carrier` | — which carriers' clocks the desk keeps stopping |
| `report cheque-customer-mix` | — how much of each account's money arrives on paper |
| `report stop-days-by-month` | — the stopped days month by month |
| `report write-off-vs-credit` | — two ways to take money off a bill, side by side |
| `report dispute-reason-mix` | — what customers argue about, and what each argument costs |
| `report payment-size-mix` | — the money that arrives, read by the size of each receipt |
| `report move-count-mix` | — how many moves a box takes |
| `report stop-reason-by-carrier` | — which carrier's boxes get stopped, and for what |
| `report cheque-status-mix` | — what became of the paper, month by month |
| `report invoice-discount-mix` | — who gets a discount, and how much of the bill it takes |
| `report audit-entity-mix` | — where the changes land, read from the audit trail |
| `report promise-amount-mix` | — promises read by the money each one was for |
| `report hold-customer-mix` | — which accounts keep getting stopped |
| `report collection-lag` | — how long after the due day the money actually arrives |
| `report adjustment-lag` | — how late a mistake is corrected, measured from the bill it was on |
| `report stop-coverage` | — how much of the fleet has ever had its clock stopped |
| `report invoice-vat-mix` | — how much of each month's billing is tax the desk only passes on |
| `report invoice-terms-mix` | — the terms the book is billed on, and the money each term carries |
| `report hold-days-mix` | — how long the stops actually last |
| `report carrier-container-mix` | — whose boxes the desk is actually holding |
| `report free-day-utilisation` | — the clocks the free days swallowed whole |
| `report line-value` | — what one line on a bill is worth, by account |
| `report payment-frequency` | — how often each account actually sends money |
| `report stop-day-cost` | — what the stopped days were worth at the kind's own rate |
| `report audit-action-mix` | — which actions fill the audit trail |
| `report dispute-age-by-reason` | — how long each kind of argument stays open |
| `report invoice-status-mix` | — what state the book is in, month by month |
| `report waiver-by-customer` | — which accounts the goodwill goes to |
| `report credit-note-size-mix` | — how big the corrections are |
| `report tariff-version-mix` | — how many rate rows each combination carries, and how many are still live |
| `report shared-payments` | — the receipts that settled more than one bill |
| `report stop-by-actor` | — who writes the stops, and how much time each of them takes off |
| `report hold-by-placer` | — who stops the accounts, and who lets them go |
| `report move-kind-mix` | — what the gate actually did, read by the kind of move |
| `report plan-size-mix` | — how the payment plans are cut up |
| `report credit-balance-mix` | — money the customers have left with the desk |
| `report promise-kept-days` | — how early or late the promises were kept, against the date promised |
| `report container-status-mix` | — where the fleet is standing right now |
| `statement` | `--customer CODE [--as-of DATE] [--from DATE] [--to DATE]` — with the customer's own ageing and allowance |
| `audit list` | `[--limit N]` |

## Data

| Command | Options |
| --- | --- |
| `import customers` | `--file CSV(code,name,billing_email,payment_terms_days,discount_bp,credit_limit,vat_rate,vat_number,interest_rate,interest_grace_days,claim_window_days,active) --actor` |
| `import containers` | `--file CSV(number,type,carrier,owner) --actor` |
| `import payments` | `--file CSV(customer,received_on,amount,method,reference,invoice) --actor` |
| `import locations` | `--file CSV(code,name,kind,country_code) --actor` |
| `import carriers` | `--file CSV(code,name) --actor` |
| `import tariffs` | `--file CSV(carrier,type,kind,free_days,basis,tiers) --actor` — the tiers column is inline JSON |
| `import bookings` | `--file CSV(code,customer,carrier,bl_number,vessel,voyage,opened_on) --actor` |
| `import moves` | `--file CSV --actor` — columns `container,booking,kind,location,occurred_on,note` |
| `export containers` | `--file PATH` — the fleet, in the shape the import reads |
| `export bookings` | `--file PATH` — the booking register, in the shape the import reads |
| `export customers` | `--file PATH` — the customer book, in the shape the import reads |
| `export vat` | `--from DATE --to DATE --file PATH` — the output-VAT return as CSV |
| `export statement` | `--customer --as-of DATE [--from DATE] [--to DATE] --file PATH` |
| `export held` | `--as-of DATE [--customer CODE] [--min-days N] --file PATH` — the money open disputes hold, as CSV |
| `export disputes` | `--as-of DATE [--customer CODE] --file PATH` — the open disputes, with the money each holds |
| `export cashflow` | `--as-of DATE [--weeks N] [--customer CODE] --file PATH` — the money plan as CSV |
| `export promises` | `[--customer CODE] [--all] [--due-within N] --file PATH` — the promises a customer made, as CSV |
| `export dso` | `--as-of DATE [--days N] [--trend N] [--customer CODE] --file PATH` — days sales outstanding as CSV |
| `export interest` | `--as-of DATE [--rate PERCENT] [--customer CODE] --file PATH` — per-customer interest as CSV |
| `export collections` | `--as-of DATE [--months N] [--customer CODE] --file PATH` — collections month by month as CSV |
| `export provision` | `--as-of DATE [--customer CODE] [--rates R1,R2,R3,R4] --file PATH` — the doubtful-debt allowance as CSV |
| `export credit-review` | `--as-of DATE [--customer CODE] [--only hold\|watch\|ok] [--by-segment] --file PATH` — the credit review, one line per account with its verdict, as CSV |
| `export call-list` | `--as-of DATE [--customer CODE] [--limit N] [--min-amount AMOUNT] --file PATH` — the day's calls in the order they should be made, as CSV |
| `export shortfalls` | `--as-of DATE [--customer CODE] [--min-amount AMOUNT] [--min-days N] [--by-segment] --file PATH` — the part-paid invoices, biggest gap first, as CSV |
| `export segments` | `--as-of DATE [--days N] [--min-accounts N] --file PATH` — the book by segment, slowest-paying first, as CSV |
| `export dunning` | `--as-of DATE [--customer CODE] [--min-days N] [--quiet-days N] [--skip-stopped] [--include-planned] --file PATH` — the dunning run as CSV, worst first |
| `export terms-drift` | `[--segment LABEL] --file PATH` — the accounts that drifted from their trade's terms, as CSV |
| `export follow-ups` | `--as-of DATE [--customer CODE] [--include-future] --file PATH` — the chase follow-ups as CSV, soonest first |
| `export cheque-bounces` | `[--since DATE] [--min-count N] --file PATH` — the cheques that came back as CSV, newest first |
| `export plan-losses` | `[--since DATE] --file PATH` — the cancelled plans as CSV, newest first |
| `export accrual` | `--as-of DATE [--customer CODE] [--kind demurrage\|detention] [--min-days N] --file PATH` — the clocks still running as CSV, biggest first |
| `export cheques` | `--as-of DATE [--customer CODE] [--status STATE] --file PATH` — the cheque drawer as CSV, soonest due first |
| `export instalments` | `--as-of DATE [--customer CODE] [--all] --file PATH` — every part of every plan as CSV, soonest due first |
| `export ageing` | `--as-of DATE [--customer CODE] [--by-segment] --file PATH` — the receivable ageing as CSV |
| `export credit-holds` | `[--customer CODE] [--all] [--stale DAYS] --file PATH` — the credit hold register as CSV |
| `export pack` | `--month YYYY-MM [--compare] --file PATH` — the month-end pack as CSV |
| `export invoices` | `[--customer] --file PATH` |
| `export periods` | `--file CSV [--customer]` — charge periods for accounting |
| `backup create` | `--file PATH` — verified zip with a checksummed manifest |
| `restore` | `--file PATH --db NEW_PATH` — refuses an existing target or a damaged file |
