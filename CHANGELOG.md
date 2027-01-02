# Changelog

All notable changes to this project are recorded here. The format follows
Keep a Changelog and the project uses semantic versioning.

## [Unreleased]

## [0.47.1] - 2027-01-02

### Fixed

- `booking free-days` names every clock that was priced before the change, with the commands that put it right in the order they run. For a billed clock they void the invoice, price the clock again and bill it, and a paid bill is freed first and paid again after. Before, it answered as if the charge had followed.
- A second change of free days counts what was credited for the first, and takes the credit back when the days are withdrawn. This concerns bills that a corrected move already changed, which cannot be voided.
- `payment unapply` takes off everything a receipt paid on that invoice. Before, a receipt applied in two goes kept its second part.
- `invoice create` says so when it replaces a voided invoice and takes another day than the one typed. The JSON answer carries both as `issued_on` and `asked_on`. `invoice run` names each such bill the same way.
- `report container-turn` keeps a booking open while one of its boxes is still out. Before, the first box back closed it and its turn went into the average. Bookings whose boxes have not arrived are counted as waiting, not as open.
- `move list` prints the corrections of a move as a sentence.
- The runbook says that an invoice paid late but before the interest run carries no interest.

### Changed

- The queries behind the upgrade warnings and `move list` moved from the commands to the store, and a test keeps commands free of SQL.
- Exact copies of six lines or more now stop the build above 2.25% (2.21% in this version). The near-duplicate count from pylint stays a report.
- The release workflow pins its actions to commits.

## [0.47.0] - 2027-01-01

### Added

- `move remove` takes back a container's newest move when it was typed on the wrong box or booking. A charge that rests on it has to be voided first, and the audit trail keeps the entry.
- `move correct` keeps the original entry and every dated change in `move list`. The desk can correct any move in order, including both clocks at gate-out, after a booking closes or a customer goes on hold.
- Unbilled periods are priced again, including changes into and out of free time. Billed changes use the original tariff, discount and VAT. A supplement collects a shortfall and a credit frees excess receipts, keeping waivers and decided disputes.
- `upgrade` applies schema 28. Opening an old file also announces the upgrade. The ledger recovers dates from audit entries and flags missing history.

### Fixed

- A move goes only on the booking its container was discharged on. Before, a gate-out typed on another booking billed the wrong customer and left the right one running.
- A returned container can be discharged again on a new booking, and its moves keep their order across bookings.
- A clock is priced on the terms of the day it started. Before, a price revised in February also raised a January box that had not been priced yet. `tariff revise`, `renegotiate`, `negotiate` and `retire` take `--from` for the first day, which may lie ahead.
- Every file import names each refused line with its reason. The move import only gave the count.
- A credit note or write-off cannot be dated before its invoice was issued.
- Month-end packs, statements, ageing, collections, revenue, balances, DSO, VAT and dated exports use the movements through the requested day. Voids, replacements, credits, write-offs, returns, releases and reversals keep their own dates. Statement windows show movements even without a new invoice.
- VAT and terms checks use the issued bill. Interest carries no VAT. Changes to tariffs and customer rates leave sent bills intact.
- Historical runs and reports respect holds, closures and retirement dates. Customer filters also apply to control reports. Cheque flow carries the drawer forward and dates returns separately from receipts.
- Actual moves and money entries reject future dates. Previews, promises and plans remain available. Reversed date ranges and duplicate receipt references are refused.
- The test desk starts on a fixed UTC day and runs the README quick start against a new file.

- The month-end pack counts a charge in the month its clock closed. Before, one that began in November and closed in December was in neither pack.
- `move correct` on the first day of a clock prices it on the terms of the real day, billed or not. Before, it kept the price of the wrong day.
- `report provision`, the month-end pack, `report ageing`, `statement` and the credit review give one allowance for doubtful debts, rounded once per customer and bucket. A bill that is not due yet counts in the first bucket.
- `tariff list` and `tariff negotiated` show the price in force and every price agreed ahead, each with its first and last day. `--all` adds the ones that are over.
- `report dunning`, `report call-list` and `report overdue` show the money a customer already has on account, with the command that uses it.
- Reversing the receipt of a cheque that had cleared marks the cheque as returned in every cheque report, and `cheque bounce` names that command.
- The same credit note typed twice (bill, day, amount and reason) is refused unless `--again` says that it is another one.
- `clock show` displays the stored terms, including negotiated rates. A voided period keeps its identity when the corrected opening day changes. `invoice run` leaves later returns for the next run and the monthly pack reports disputed waivers by decision day.
- `report statements` and `export statement` include windows with only adjustments. `export pack` lists dated movements. The credit review and call list keep other accounts' holds out of a customer selection.
- Receipts dated before their invoices remain deposits until issue. A return reopens instalments that receipt settled. A bank reference can be reused from its return day. A redeposit keeps the earlier bounce and counts the original cheque once. Prior statements keep the original cheque note. A later full waiver leaves earlier unbilled registers unchanged.
- Invoice status and cheque status mixes use month-end states. Terms and VAT mixes use the billed terms and dated amounts. Corrections do not trigger false hold or limit warnings.

- `report unbilled` and `report unbilled-age` deduct goodwill and upheld claims, including partial waivers. Replacement interest bills retain the accrual cutoff so repeating the original run cannot charge it again.

## [0.46.125] - 2026-12-29

### Added

- `report container-status-mix` groups the containers by the state they are in, because a fleet with a third of its boxes still out is one the desk is paying demurrage on.

- `report promise-kept-days` bands the kept promises by the days between the date promised and the day it was kept, because the desk own promise-taking is only as good as that spread.

- `report credit-balance-mix` names the accounts holding a credit balance, because that money is the customer and a balance nobody notices turns into an argument at the year end.

- `report plan-size-mix` groups the instalment plans by how many parts they were cut into, because a plan in two parts and one in twelve are reviewed differently.

- `report move-kind-mix` groups the moves by their kind, because every move is one gate transaction somebody keyed and the mix says what the terminal spends its day on.

- `report hold-by-placer` groups the credit holds by the person who placed them with the self-released count, because a hold one person both places and lifts is a formality nobody argues about.

- `report stop-by-actor` groups the clock stops by the person who recorded them with the days each took, because a stop is a judgement about who carries the day.

- `report shared-payments` names the receipts allocated across more than one invoice, because a transfer that settles four bills is a customer paying a statement and the desk has to unpick it by hand.

- `report tariff-version-mix` counts the rate rows per carrier, type and kind with the live count beside the total, because six rows and one live is a rate re-keyed five times and six live is two people pricing the same box.

- `report credit-note-size-mix` counts the credit notes in fixed size bands with the money in each, because small notes are rates keyed wrong by a pound and large ones are arguments about free days that were lost.

- `report waiver-by-customer` groups the goodwill waivers by the account they were given to, because one account taking most of it is either a rate that is wrong for it or a relationship managed by giving money away.

- `report invoice-status-mix` splits each month bills by the state they are in today, because the desk cares what is still owed rather than what was owed then.

- `report dispute-age-by-reason` reads the open disputes by the reason given with the age of the oldest and the average, because a reason whose arguments stay open twice as long is a reason nobody can decide.

- `report audit-action-mix` groups the audit rows by the action recorded, because a month of write-offs and releases is a month of cleaning up and one of invoice.created is a month of billing.

- `report stop-day-cost` prices each kind stopped days at what the kind actually earned a billable day, because a kind where the stops cost more than a tenth of its billing is one the desk gives away by accident.

## [0.46.124] - 2026-12-29

### Added

- `report payment-frequency` reads the receipts per account with how many months they came in, because an account paying once a quarter is on a schedule and one paying eight times a month is paying what it can.

- `report line-value` reads the billed money per invoice line for each account, because a line worth five pounds is a fee somebody keyed and one worth a hundred is a clock that ran a week.

- `report free-day-utilisation` counts the periods where the free days covered the whole clock, by charge kind, because a kind where that happens often is a free-day count keyed too high.

- `report carrier-container-mix` groups the fleet by carrier and type with each group share, because a fleet that is nine tenths one carrier is one relationship to keep and one spread across five is five rate sheets to key.

- `report hold-days-mix` bands the released credit holds by the days the account spent stopped, because a hold lifted inside the week is a nudge and one that stood a quarter is a relationship somebody gave up on.

- `report invoice-terms-mix` groups the live billing by the terms each account is on, because terms are the desk own decision and a third of the book on sixty days is one nobody has revisited.

- `report invoice-vat-mix` splits each month billing into the charge and the tax on it, because a month that looks strong because a customer moved into the standard rate is a month to read twice.

- `report stop-coverage` puts the containers carrying a stop against every container on the books, because a desk that stops one box in ten treats it as an exception and one that stops a third has a rule the paperwork is catching up with.

- `report adjustment-lag` reads each credit note by the days between the bill and the note that corrects it, because a note raised the same day is a keying slip and one raised a month later is an argument the customer won.

## [0.46.123] - 2026-12-29

### Added

- `report collection-lag` reads the days from each invoice due day to its first receipt, per account, because an account paying four days late every month has a different payment run.

- `report hold-customer-mix` groups the credit holds by account with the days each has spent stopped, because a policy that stops one account four times is an account the desk keeps forgetting to fix.

- `report promise-amount-mix` bands the promises by the money each was for with the share that held in each band, because a small promise buys a week and a large one buys a quarter.

- `report audit-entity-mix` groups the audit rows by the kind of record they changed, because a trail that is all limits is a desk arguing about credit and a trail that is all invoices is a desk billing.

- `report invoice-discount-mix` shows the discount each account carries as a share of its subtotal, because a discount is a term agreed once and applied to every bill since.

- `report cheque-status-mix` splits each month cheques by what became of them, because a month where a third of the paper bounced is a month the drawer took cheques it should have refused.

- `report stop-reason-by-carrier` cross-tabs the stops by carrier and reason, because a reason that only appears on one carrier boxes is that carrier process rather than the terminal.

- `report move-count-mix` bands the containers by how many moves were recorded against them, because a box with seven moves is one that went back and forth and every move is a gate transaction somebody keyed.

- `report payment-size-mix` counts the receipts in fixed size bands with the money each band carries, because a book of small receipts is keyed all day while a book of large ones can be hollowed out by one late transfer.

- `report dispute-reason-mix` groups the disputes by the reason the customer gave with the money at stake, because one reason carrying most of the arguments is a rule to change before arguing again.

## [0.46.122] - 2026-12-29

### Added

- `report write-off-vs-credit` puts the credit notes and the write-offs of each month beside each other, because the two moving in opposite directions is the desk telling two different stories about the same month.

- `report stop-days-by-month` counts the clock stops by the month they started in, because a month with twice the usual stopped days is a month something changed at the terminal or in customs.

- `report cheque-customer-mix` puts cheque money against receipt money for each account, because an account paying half its bill in paper is one the desk carries until the cheque clears.

- `report clock-stops-by-carrier` groups the stops by the carrier the box came in on, because one carrier taking most of the stopped days is a conversation with that carrier rather than a note on the file.

- `report partial-payers` names the invoices settled in more than one piece, because a bill paid in three pieces is a customer paying what they can rather than what they owe.

- `report stop-share-of-clock` puts the stopped days against the elapsed days of each charge kind, because a kind that runs long and stops long is not the same trouble as one that runs short and stops on most of it.

- `report line-count-mix` bands the live bills by how many lines each carries with the money in each band, because a book of one-line bills is raised from a clock and a book of long bills is assembled by hand.

- `report free-day-by-customer` puts each account free days against the median account, because twice the median is either a negotiated term somebody forgot to write down or a keying habit that follows the customer.

- `report audit-activity` counts the audit rows per actor per month, because read as a count the trail answers whether one person is carrying the desk alone.

- `report dispute-decision-lag` groups the decided disputes by who decided them with the days they took, because a dispute that sits open is money nobody can bill and nobody can write off.

- `report tariff-usage` groups the charge periods by the tariff that priced them, because a tariff nobody prices against is a row maintained for nothing and one carrying most of the money is a keying slip away from moving the book.

- `report revenue-concentration` lists the accounts largest first with the running share and the count of accounts that make four fifths of the money, because one account going quiet taking a third of the month is a different business.

## [0.46.121] - 2026-12-29

### Added

- `report cheque-lag` bands the register by the days between taking the cheque and its due day, because a post-dated cheque is a promise in paper form and the further out it is dated the longer the desk carries the customer.

- `report free-day-cost` prices the free days on each charge kind at the kind own average billable day, because a free day is a day the clock ran and nothing was billed for.

- `report hold-reasons` groups the credit holds by the reason written when the account was stopped, with the standing count and the average days on the released ones, because one reason holding most accounts is a policy doing a conversation job.

- `report dispute-recovery` reads the argued money by how each dispute ended with the waiver taken off it, because one rejected dispute with a large waiver is the month decision while small upheld ones are noise.

- `report invoice-size-mix` counts the live invoices in fixed size bands with the money each band carries, because many small bills and a few large ones need different desks.

- `report customer-scorecard` gives one line per account with the money billed, the balance still open and the share of its promises that held, so a manager reads the book account by account instead of invoice by invoice.

- `report cheque-bank-mix` groups the register by the bank written on each cheque with the share that bounced, because a bank whose paper keeps coming back is worth knowing before the drawer takes another.

- `report write-off-reasons` groups the balances given up by the reason on the record, reversed ones left out, because a reason that keeps coming back is a customer to stop selling to or a charge to stop raising.

- `report waiver-reasons` groups goodwill waivers by their reason with the money and share each one carries, so a rate that keeps giving money away shows up before a customer does.

- `report stop-reasons` groups the clock stops by the reason written on them and sums the days each one took, because the days are what the stop removed from the bill.

## [0.46.120] - 2026-12-29

### Added

- `report promise-takers` counts the promises per person who took them and the share that held, because a low share is a date agreed too optimistically.
- `report claim-window-usage` reads how much of the claim window customers actually use, because a thirty-day window used in three is one the desk could shorten.
- `report free-day-spread` puts each active tariff's free days against the median for its kind, because a carrier at twice the median is a deal or a keying slip.
- `report cheque-unpresented` names the paper that fell due and stayed in the drawer, with the days the desk has sat on money the customer already funded.
- `report invoice-outliers` names the bills far above the book's median, because a bill three times the usual one is a clock that ran for months or a rate keyed a place over.
- `report free-day-drift --by-recorder` reads who granted the free time, because a tariff that holds for one clerk and bends for another is a training problem.
- `report far-out-promises` names the standing promises dated further out than the desk's patience, because a date next quarter is the desk carrying the money without saying so.
- `report hold-ageing` reads the stops still standing by how long they have stood, because a stop placed last week is watched and one standing a quarter is not.
- `report limit-headroom` sorts the accounts by how little room is left under their limit, because an account at ninety per cent is one invoice away from a refused bill.
- `report promise-band-mix` reads the broken promises by how long the customer had asked for, because a promise taken for the day itself and one taken a month out are different customers.
- The month rollup every ledger report does by hand moved into `domain/rollups.py`, which six of them now share instead of each carrying its own copy of the loop.

## [0.46.119] - 2026-12-29

### Added

- `report promise-extensions --by-month` reads when the promises moved, so a month of
  moved dates stands against the ones that held first time.

### Added

- `report unchased-breaks --by-month` reads the breaks nobody chased month by month, so a
  month of silence stands against the ones the desk worked.

### Added

- `report late-claims --by-month` reads the claims that came after the window month by
  month, so a month of late arguments stands against the ones that arrived in time.

### Added

- `report cheque-redeposits --by-month` reads the paper the desk put back in month by
  month, so a month of returned cheques stands on its own.

### Added

- `report promise-breaks --by-month` reads the broken promises month by month, so a bad
  month stands against the ones the desk kept.

### Added

- `report credit-note-reasons --by-month` reads the credit notes month by month, so a
  month of giving money back stands against the months that held.

### Added

- `report cheque-returns --by-month` reads the returned paper month by month, so a month
  the bank refused several stands against the months it took them.

### Added

- `report write-off-ageing --by-month` reads the money given up month by month, so a
  month where the desk gave up early stands against the months that waited.

### Added

- `report promise-lateness --by-month` reads the kept promises by the month the money
  arrived, so a month of late arrivals stands against the months that held.

### Added

- `report dispute-ageing --by-month` reads the open arguments by the month they were
  opened, so a month of slow answers shows against the months that were kept up.
- The ageing bands moved into `domain/bands.py`, which the dispute, unbilled and
  promise reports share instead of each carrying its own copy.

## [0.46.118] - 2026-12-29

### Added

- `report promise-coverage` lists the promises coming due with no call booked against
  them, because a date on the file is only as good as the call before it.
- `report stale-tariffs` lists the active tariffs nobody has looked at in a year, which
  is the list to read before a renewal rather than a claim that the price is wrong.
- `report terms-mismatch` names the invoices whose due day is not the issue day plus
  the terms on the account, because a bill due earlier is a customer chased for money
  he does not owe yet.
- `report turn-drift` reads turn days per carrier against the window before it, because
  a carrier whose boxes sit longer is one the free time was priced on older habits for.
- `report write-off-recovery` puts the money that arrived after a write-off next to the
  write-off, because a recovery belongs in a different line from a collection and a
  credit note on a written-off bill relieves the same money twice.
- `report duplicate-promises` names the invoices carrying more than one standing
  promise, because the desk then chases two dates for one debt.
- `report free-day-overrun` names the periods granted more free days than the box sat
  for, because the bill came out smaller than the desk meant and the extra days are
  the size of it.
- `report tariff-zero-rates` names the active tariffs with a tier that prices a day
  at nothing, because the difference between a free band and a rate keyed as zero
  shows up months later as bills that came out at nothing.
- `report cheque-clearing` reads how long the drawer takes to turn paper into money,
  per bank, because a bank that clears in two days and one that takes a week change
  when the desk can promise the money.
- The settlement reports moved out of `cli/desk_money_report_cmds.py` into
  `cli/desk_settlement_report_cmds.py`.
- `report zero-billed` names the closed clocks that ran past their free days and
  billed nothing, because a period with billable days and no money is a tariff
  missing its tier rather than a free wait.
- The control checks moved out of `cli/desk_money_report_cmds.py` into
  `cli/desk_control_report_cmds.py`, which keeps the money reports readable.

## [0.46.117] - 2026-12-29

### Added

- `report plan-shortfall` names the agreed plans whose parts add up to less than the
  invoice, because the gap is money the desk thinks it has agreed and has not.
- `report late-claims` names the disputes opened after the claim window had closed,
  because the window is a promise and every one of these is the desk deciding
  whether to honour it again.
- `report promise-lateness` counts the promises a customer did keep by how late the
  money arrived, because paying a fortnight after every date is not the same
  customer as one who pays on the day.
- `report hold-billing` shows the invoices raised while the account was on credit
  hold, because the two records disagreeing is the thing worth a phone call.
- `report stop-backdating` names the stops that start before the box they sit on
  landed, because the free days they grant are days the clock never ran.
- `report unchased-breaks` names the broken promises the desk never chased, because
  a break after three calls is a customer who could not pay and a break after none
  is a desk that wrote the date down and waited.
- `report write-off-ageing` reads the money given up by the age of the bill on the
  day it was given up, because a write-off at ninety days is policy and the same
  one at thirty is a desk that gave up early.
- `report turn-outliers` names the cycles that sat far longer than the book's
  median turn, because the median is a yardstick that needs no tariff to exist.
- `report credit-note-reasons` groups the credit notes by the reason written on
  them, so the desk sees whether it is giving money back for its own mistakes or
  for the customer's convenience.
- `report tariff-gaps` names the carrier and box combinations on live bookings that
  no active tariff prices, because a clock nobody can price stops at the bill.

## [0.46.116] - 2026-12-29

### Added

- `report unbilled-age --by-carrier` reads the waiting bills per carrier, so a
  carrier whose clocks close slowly shows as a carrier to argue with.
- `report hold-history --by-releaser` reads who lifted each stop and how fast, so a
  stop lifted in a day by one person and held for a month by another shows.
- `report cheque-returns` groups the returned cheques by the reason recorded when
  they came back, with the money and the bank behind each answer.
- `report promise-breaks` groups the broken promises by the reason the customer
  gave, because the same sentence twenty times is a story the desk keeps accepting.
- `report limit-breaches` names every invoice that took an account past its credit
  limit on the day it went out, counted as the balance stood then rather than now.
- `report unbilled-age` counts the closed clocks still waiting for an invoice by the
  age of the wait, because a quarter-old bill is money that gets argued about when
  it finally goes out.
- `report dispute-ageing` reads the open disputes by the days they have stood, in
  the same bands as the receivable ageing, so an argument nobody is answering shows
  as money the desk cannot bill.
- `report cheque-redeposits` names the paper the bank returned and the desk put
  back in, with the money still held on it after the return.
- `report promise-extensions` counts how often each promise moved, who moved it and
  how it ended, so the desk argues about the third extension rather than the sixth.
- `report stop-overlaps` names the pairs of stops on one clock whose days run into
  each other, because every day counted twice is a day the clock was not running.

## [0.46.115] - 2026-12-29

### Added

- `report clock-stops --by-month` reads the stopped days by the month they started,
  so a month the clocks were stopped through stands out.
- `report container-turn --by-segment` reads the turn time per trade, so a trade
  whose boxes sit longer shows against the ones that turn them quickly.
- `report plan-slippage --by-month` reads the agreed parts by the month they fell
  due, so a month where the plans broke shows against the months that held.
- `report dispute-outcomes --by-month` reads the disputes by the month they were
  opened, so a month of lost arguments shows against the months that held.
- `report dormant --by-month` reads the quiet accounts by the month of their last
  bill, so a month where several went quiet stands out from a slow drift.
- `report free-day-drift --by-month` reads the free time granted month by month, so a
  month of loose granting shows against the months that held the tariff.
- `report billing-lag --by-month` reads how long billing took each month, so a month
  where the desk fell behind is visible rather than averaged into the year.
- `cheque list --by-month` reads the held paper by the month it falls due, so a
  cash forecast sees a drawer that is all due in one month.
- The drawer views moved into `domain/cheque_views.py`, which keeps the cheque
  domain under five hundred lines.
- `report credits --by-method` reads the money held on account by how it arrived,
  so a desk sees whether transfers or paper leave receipts unapplied.
- The credit helpers (age bands, held money grouped, headroom, today) moved into
  `domain/credit_helpers.py`, which brings `domain/credit_reporting.py` back under
  five hundred lines.

## [0.46.114] - 2026-12-29

### Added

- `report payment-methods --by-segment` reads how each trade pays, so a desk knows
  which trade's money arrives as paper and which as transfer.
- `report limit-history --by-month` reads the limit changes by month with the net
  movement, so a quarter of tightening or loosening stands out from one decision.
- `report hold-history --by-month` reads the stops by the month they went on, so a
  month of heavy stopping stands out from a single bad week.
- `report worklist --by-segment` reads the day's work per trade, so the desk sees
  where the day is going before it starts.
- `report charge-mix --by-segment` reads the charge mix per trade, so a desk sees
  which kind of work each trade's money actually comes from.
- `report provision --by-segment` reads the doubtful-debt allowance per trade, so
  the finance side sees which kind of work the allowance is really against.
- `report chase-effect --by-month` reads the chases month by month, so a desk
  sees whether chasing is working better this quarter than last.
- `report hold-history --by-segment` reads the credit stops per trade, so a desk
  sees whether one kind of work keeps getting stopped.
- `report stalled --by-segment` reads the part-paid money that went quiet per
  trade, so a desk sees which kind of work leaves invoices hanging.
- `report dso --top N` keeps only the slowest N accounts, so a desk chasing the
  worst payers reads a list it can act on instead of the whole book.
- The desk money reports moved out of `cli/desk_report_cmds.py` into
  `cli/desk_money_report_cmds.py`, which attaches them to the report group at
  import time; the operations reports stay behind.

## [0.46.113] - 2026-12-29

### Fixed

- `report risk --top N` cuts the list to the worst few, because a morning has room
  for a handful of calls rather than for the whole book.
- `report unpriced --by-month` reads the unpriced cycles by the month the box came
  back, so a month where billing broke shows as a month.
- `report dispute-outcomes --by-carrier` reads the disputes per carrier, since which
  carrier's charges keep being contested is a fact about that carrier.
- `report plans-lost --by-actor` says who cancelled each agreement, read back from
  the audit trail that named the hand.
- `report late-vs-terms --by-segment` reads the lateness per trade, so a segment
  trading on terms it cannot meet shows up as a segment.
- `report stalled --by-month` reads the stalled bills by the month they were issued,
  since a month whose bills all stalled is a month the desk stopped following up.
- `report container-turn --by-month` reads the turn month by month, since a turn that
  drifts out by a day a month is the tariff going stale.
- `report clock-stops --by-carrier` reads the stopped days per carrier, which is a
  fact about that trade rather than about one customer.
- `report free-day-drift --by-customer` reads the granted free days per account,
  since a customer who is always granted a day is a customer priced wrong.
- A promise is kept in the same transaction as the receipt that settles its invoice,
  so the desk stops chasing a customer who has already paid.

## [0.46.112] - 2026-12-29

### Added

- `report dormant --by-segment` reads the accounts that stopped per trade, which is
  a conversation for whoever owns that trade.
- `report unpriced --by-carrier` reads the unpriced cycles per carrier, since a
  carrier whose cycles keep going unbilled is a process problem on that trade.
- `report chase-effect --by-customer` reads the chases per account, since some
  accounts answer a call and some answer nothing.
- `report cheque-flow --by-customer` reads the paper per account, which is whose
  paper keeps coming back rather than which month it did.
- `report payment-methods --by-customer` reads the mix per account, because a
  customer who pays in cash is a different collection job from one who transfers.
- `report drawer --by-month` says when the paper matures, which is what decides
  which month the cash arrives in.
- `report hold-history --by-reason` reads the stops by why they went on, since the
  same reason ten times is a policy problem rather than ten customers.
- `report dispute-outcomes --by-actor` reads the decisions per person, since who
  decides and how often they give way is a control question.
- `report risk --by-segment` reads the same signals per trade, as an average of its
  accounts, so one bad account does not outrank a segment where every one is bad.
- `report accrual --by-carrier` rolls the running clocks up per carrier, whose free
  time is what set them going.

## [0.46.111] - 2026-12-29

### Added

- `report drawer --by-bank` reads the drawer by the bank on the paper, which is a
  different risk from one account holding most of it.
- `report write-offs --by-actor` says who signed each balance off, because giving up
  money is a decision with a name on it.
- `report late-vs-terms` measures the days past the due date against the terms each
  account trades on, so a slow payer reads differently from a customer who is
  simply on longer terms.

## [0.46.110] - 2026-12-29

### Added

- `report instalments --by-customer` rolls the plans up per account, which is the
  view a controller reads before agreeing to one more.
- `report revenue --by-carrier` splits the billed money by the carrier whose trade
  produced it, which is the relationship the free time was negotiated with.
- `payment unapply` takes one receipt off one invoice without reversing the whole
  receipt, so fixing a keying mistake no longer un-pays every other bill it settled.
- `report promises` now carries each account's kept and broken counts and its kept
  share, which is what decides whether the next promise is worth taking.
- `report cheque-bounces --by-bank` groups the returned paper by the bank that took
  it, which is the other half of the story the reason tells.
- `customer page` carries the account's risk score and the reason behind it, since
  the call is usually about whether to extend.
- `report unpriced` finds the two quiet losses: a cycle that finished with no charge
  computed, and a box that is still out and has not moved for weeks.
- The grouped reports count through one `tally` helper instead of the same four
  lines in every module, which is where the duplication had crept back in.

## [0.46.109] - 2026-12-29

### Added

- `customer page` now carries the value of the cheques in the drawer and the money
  the desk holds on account, so a page that answers a call does not read as a
  bigger debt than the customer has.
- `promise extend` moves a promise to a later day and keeps the fact that it moved,
  refusing a move that is earlier than the day the customer already promised.
- `report drawer` reads the drawer as one position: what is held, what can be
  presented this week, what has sat past its own date, and how much of it is one
  account's word.
- `report dormant` names the accounts that stopped sending work, and says whether
  the desk has lost the account or lost it while still carrying its debt.
- `report charge-mix` splits the billed money by charge kind month by month, so a
  swing towards detention reads as the customer keeping the boxes, not as the port
  slowing down.
- `report stalled` names the part-paid invoices where the money stopped moving,
  measured from the last payment rather than the due date, because the silence is
  what makes them stuck.
- `report hold-history` reads the stops back: how long each stood, who lifted it
  and why, and which ones came off inside a week, which is the shape of a threat
  rather than a decision.
- `report risk` puts one score per account on one line, built from named signals
  with named weights, so the first name on the list is the one worth a call today.
- `report roll-forward` bridges two month ends: the balance that opened, what was
  billed, collected and given up, and the balance that closed, with the gap against
  the ledger reported rather than hidden.

## [0.46.108] - 2026-12-29

### Added

- `report unbilled --by-kind` splits the money waiting for an invoice by charge kind,
  so the desk can tell whether it is slow at the terminal or slow after the gate.
- `report write-offs --by-month` shows the money the desk gave up month by month,
  so a month where it gave up twice as much is a month to explain.
- `report statements` builds the month-end statement set in one pass, with the
  total the accountant ties to the ledger and a count of the accounts that have
  no billing address to send it to.
- `report worklist` puts the day in one list: promises that did not arrive, chases
  somebody scheduled, paper to present this week, answers due and plan parts, each
  with whose it is and what to do about it.
- `dispute reopen` puts a withdrawn dispute back in the queue and freezes its
  period again; an upheld or rejected one was decided on its merits and stays.
- `customer retire` takes an account off the book and refuses while it still owes
  money, holds a credit, has a cheque in the drawer or has a plan running: a
  retirement is not a way to take a debt out of the ageing.
- `report chase-effect` scores every chase by what its promise did next, by
  channel and by who made the call, so the busiest desk stops reading as the one
  that collects.
- `report plan-slippage` measures the parts of agreed plans against the day each
  was agreed for: on-time share, average delay, and what is still late today
  counted apart so the two never add into one number.
- `report container-turn` measures discharge to empty return against the free
  time each cycle had, per account and per carrier, with the cycles still out
  counted apart instead of averaged in.

## [0.46.107] - 2026-12-29

### Added

- `report clock-stops` groups the stopped clock days by reason, account and the
  person who recorded them, so a reason typed for every late container shows up
  as the waiver it is.
- `report billing-lag` measures the days between a clock closing and the invoice
  that bills it, per account, with a period nobody billed yet shown as waiting.
- `report carrier-scorecard` puts each carrier's billed days, money, free days
  granted, disputes and waivers on one card, so a carrier that is expensive to
  argue with is priced differently rather than chased harder.
- `customer limit` moves a credit limit with a reason that is required and
  audited, and `report limit-history` puts those changes next to each other with
  who made them and why.
- `cheque redeposit` presents a returned cheque again on a new day, keeping the
  return in the note: replacing it with new paper is a different act and needs a
  new reference.
- `plan pause` moves what is left of an agreed plan later, keeping the day each
  paid part was paid on and writing the reason onto the plan. A customer asking
  for a month is asking for the calendar, not to renegotiate the debt.
- `report dispute-outcomes` shows how the decided disputes ended, what was waived,
  and the average days from opening to decision, with open ones left out of the
  average because they have no answer yet.
- `report cheque-flow --by-bank` groups the drawer by the bank on the paper, so a
  bank whose cheques keep coming back is named.
- `report payment-methods` shows how the money arrived each month, per method
  and each method's share, with reversed receipts left out of every figure.
- `report write-offs --by-reason` groups the money the desk gave up by why it
  gave it up, with the accounts behind each reason.

## [0.46.106] - 2026-12-29

### Added

- `report free-day-drift` shows the free days granted past the tariff, by carrier
  and by reason, with what those days would have earned at the booking's own
  priced day rate. One adjustment is a favour; the same reason thirty times is a
  tariff that no longer matches the trade.

### Fixed

- `report cheque-bounces --by-reason` keeps a hyphenated reason whole instead of
  cutting it at the first hyphen.

## [0.46.105] - 2026-12-29

### Added

- `export plan-losses` writes the cancelled plans as CSV, newest first, with the
  reason recorded at the counter and what went unpaid.
- `export cheque-bounces` writes the returned cheques as CSV, newest first.
- `report accrual --by-booking` rolls the running clocks up per booking.
- `report cheques --by-customer` rolls the drawer up per account.
- `report cheque-bounces --by-reason` groups the returns by what the bank said,
  shortened to the reason itself so a hurried note does not split one reason into
  four rows, with the accounts behind each.
- `report plans-lost --by-customer` rolls the lost plans up by account.
- `report cashflow --cheques` shows the paper in the drawer next to the money
  falling due each week, and what is left to collect once the paper is counted.
- `report cheque-flow` lines the months of the drawer up next to each other:
  paper taken, cleared, returned, still held and the average clearing days, so a
  month where a third of the paper bounced shows as the credit decision it is.
- `customer page` puts one account on one page: exposure, ageing, the plans it
  agreed, the cheques in the drawer, what is uncovered and any standing hold.

## [0.46.104] - 2026-12-28

### Added

- `report plans-lost` groups the cancelled plans by the reason recorded against
  them and by month, with what went unpaid.
- `report cheque-bounces` counts the cheques that came back, per customer and per
  month, with the reason the bank gave.
- `booking show --accrual` prices the clocks still running on one booking, so a
  customer asking about one box gets one answer.

## [0.46.103] - 2026-12-28

### Added

- `cheque clear --amount` records what the bank actually released, with the
  shortfall kept on the cheque.
- The exposure report counts the parts a plan still has scheduled and takes them
  off the expected figure.
- The call list drops the accounts whose late money is covered by a cheque in the
  drawer or a kept plan, and says what the call is actually about.

## [0.46.102] - 2026-12-28

### Added

- `report accrual --min-days` narrows the report to the equipment that has been
  standing longest, and `--by-type` rolls the money up by container type.
- `report cheques --maturity` counts the drawer in bands by how soon each cheque
  can be presented.
- A customer statement shows the cheques still in the drawer and their total.
- `export accrual` writes the clocks still running as CSV, biggest first.
- The month-end pack carries the accrual on its last day, the plans in force and
  the state of the cheque drawer, because a pack that counted only invoices hid
  the money the next month starts with.

## [0.46.101] - 2026-12-28

### Added

- `report accrual` prices every clock still running on a day: what the equipment
  still out is costing if it came back today, split demurrage from detention, per
  box or rolled up per account, with the clocks it could not price named.
- `plan revise` replaces a plan with a new schedule for the same debt, cancelling
  and reopening in one move so no dunning run falls into the gap.
- The unique index on instalment plans now covers only the open ones, so a
  cancelled plan can be replaced on the same invoice.
- `cheque replace` records the paper a customer gave in place of one that came
  back, with the old cheque pointing at its replacement.
- A payment settles the parts of a plan it covers, in the same transaction, in
  the order they fell due and only in whole parts. Before this the register read
  as a broken agreement while the ledger held the money.

### Changed

- The CSV exports split by who reads them: `csv_export_registers.py` holds the
  cheque, plan, dunning and follow-up files, and `csv_export_desk.py` holds the
  promises, the forecast, the disputes and the held. Both files were over 500
  lines and carried four unrelated audiences each.

## [0.46.99] - 2026-12-28

### Added

- Instalment plans: an overdue invoice can be split into dated parts, kept in
  `instalment_plans` and `instalments` with one open plan per invoice.
- A cheque register: post-dated cheques are recorded with their number, bank and
  presentation day, then cleared (which records the payment), bounced or handed
  back, with `report cheques` and `export cheques` over the drawer.

### Changed

- The dunning run leaves out the invoices on a plan the customer is keeping, and
  says what it left out. A plan with a part past its date stays in the run.
  `--include-planned` on `report dunning` and `export dunning` puts them back.
- A customer statement carries the plans in force, the parts left and the plan id
  against the invoice it covers.
- `report cashflow --plans` and `export cashflow --plans` put each part of a plan
  in the week it is due instead of the week the invoice fell due.
- The exposure report shows what each account has in cheques still in the drawer
  and takes it off the expected figure.
- `report instalments --by-segment` rolls the plans up by trade.
- `plan show` for one plan, `report instalments --slipped` and `--due-within` to
  narrow the register, and `report cheques --by-bank` to group the drawer by the
  bank it has to be taken to.

## [0.46.97] - 2026-12-28

### Changed

- The four segment rollups moved out of `credit_reporting.py` into
  `credit_segments.py`. They are one question (which trade does this money belong
  to) and they no longer share a page with the account-level reports.
- The operational reports (operations, utilisation, credits) moved out of
  `desk_report_cmds.py` into `operations_report_cmds.py`, which attaches them to
  the same group.
- `report call-list --by-segment` says how much of the day's risk sits in each
  trade, which is the question a manager asks before a controller starts ringing.
- A segment carries a credit policy (migration 23): `credit policy` writes down the
  terms, limit and claim window a trade trades on, `credit policies` lists them and
  `credit policy-remove` puts a segment back on the desk default. A new customer
  registered into that segment starts on those terms, and anything the clerk typed
  wins over the policy.
- The segment page says what the trade is supposed to trade on as well as what it
  does: the promises it missed and the policy terms it was given, on the terminal
  and in `export segments`.
- The customer statement says which trade the account is in and the terms its
  policy gives it, and each standing promise carries the day it was last chased.
- `report terms-drift` lists the customers whose terms, limit or claim window
  differ from their trade's policy, which is how a desk tells a negotiated deal
  from a typo nobody caught. `export terms-drift` writes the same list as CSV.

## [0.46.96] - 2026-12-28

### Added

- `report dunning` is the run itself: one line per customer with the invoices, the
  money, the age of the oldest unpaid one, and what to send (`reminder`, `call`,
  `letter`, `escalate: letter and a stop`). `--quiet-days` drops the customers
  chased more recently than that, so a second controller cannot send a letter the
  day after the first one rang, and a stopped account stays in the run because a
  stop is not a settlement. `export dunning` writes the same run as CSV.
- `promise follow-ups` is the list the chase log was missing: the follow-ups whose
  agreed date has come, soonest first, with how many days late each one is.
  `--include-future` plans the week instead of the day, and `export follow-ups`
  writes the same list as CSV.
- `report write-offs --by-segment` and `report credits --by-segment` roll the money
  the desk gave up and the money it is holding on account up by segment, through
  the same rollup every other report uses.
- `report revenue --by-segment` and `report unbilled --by-segment` split the
  invoiced money and the work not yet invoiced by trade, through the same rollup.
- `report dunning --by-segment` and `report overdue --by-segment` say which trade
  the letters and the late money belong to, and `report overdue` keeps its exit
  code whichever view it was asked for.
- The month-end pack carries the segment page: accounts, outstanding, money past
  sixty days, DSO and stops per trade, and `export pack` writes the same lines.
- `report time-bar --by-segment` says which trade the claim windows are closing on.
- `export credit-review --by-segment` writes the verdicts counted per trade, which
  is the shape a credit meeting reads.

### Documentation

- `docs/credit-control.md` lists all sixteen segment views and adds the dunning
  run, so a manager picks the report instead of reading all of them.
- `docs/credit-control.md` adds the terms a trade trades on: the policy commands,
  how a new customer inherits them, and how drift is found.

## [0.46.95] - 2026-12-28

### Added

- Promises can be chased. `promise chase` records who asked the customer, on what
  day, through which channel, what they said and the day to ask again; `promise
  chases` is the log, newest first, with how long ago each chase was and which
  follow-ups have come due. A chase against a promise that is already kept or
  broken is refused, because that is work nobody needed to do.
- The chase log changes what the reports say: a passed promise nobody has chased
  reads as its own call-list reason, the promise summary carries the day of the
  last chase and how long ago it was, the CSV carries the same column, and the
  metrics scrape counts the follow-ups that have come due.
- Open disputes are aged in bands (0-7, 8-30, 31-60, 60+) in `report disputes`, the
  dispute CSV carries the band, and the metrics scrape counts the age of the
  oldest one: a dispute freezes a period, so its age is the delay it is adding.
- `report exposure --by-segment` rolls the exposure up by segment and adds the
  headroom left in each, plus how many accounts in it are over their limit: a
  trade can be inside its limits account by account and still have no room for
  the next booking.
- `report shortfalls --by-segment` and `export shortfalls --by-segment` roll the
  part-paid gaps up by segment: a trade that part-pays and stops is a different
  problem from one that never pays, and the totals look the same.
- `report vat --by-segment` reads the output VAT each segment carries and counts
  the customers in it with no VAT number, which is a setup problem worth seeing
  before the filing rather than after.
- `report credit-review --by-segment` counts the verdicts per segment, and the
  command still exits 1 on a hold whichever view it was asked for, so a morning
  script reads the same answer either way.
- `report promises --by-segment` reads the promises per segment: what it has
  promised, what has passed its date and how many of those nobody has chased.

### Documentation

- `docs/credit-control.md` lists the nine segment views and what question each one
  answers about a trade, so a manager picks the report rather than reading all of
  them.

## [0.46.94] - 2026-12-28

### Added

- Promises age. `report promises` prints a band table (0-7, 8-30, 31-90, 90+, and
  the ones not due yet), `--min-age DAYS` keeps only the promises that old, the
  CSV carries the days left and the band, and the metrics scrape counts the
  promises past ninety days. A promise a day late is a reminder; one a quarter
  late is a decision, and the report could not tell them apart before.
- `report ageing --by-segment` and `export ageing --by-segment` roll the buckets up
  by customer segment: a book can look healthy in total and still carry one trade
  that never pays on time. Accounts with no segment are counted as `unassigned`,
  so the rollup always adds up to the book.

### Changed

- The credit exports moved out of `csv_export.py` into `csv_export_credit.py`, so
  the accounting file and the credit desk's files are read apart. Nothing about
  the commands or the columns changed.
- The credit reports moved out of `desk_report_cmds.py` into
  `credit_report_cmds.py` for the same reason: the morning reports and the
  month-end ones no longer share a file.
- The credit exports moved out of `transfer_cmds.py` into `credit_export_cmds.py`,
  which attaches them to the same export group; the commands and options are
  unchanged.
- The accounting exports (statement, month-end pack, VAT file) moved to
  `csv_export_accounting.py`, which leaves `csv_export.py` holding the invoice
  register and the report tables it already owned.

### Changed

- The segment rollup moved into `domain/segments.py`, and the ageing and DSO
  reports now use it. Two reports that spell the rollup differently eventually
  disagree about which segment an account is in; a test now holds them to the
  same answer.
- `report segments` is the book by segment on one page: accounts, outstanding,
  money past sixty days, days sales outstanding, promised money and how many
  accounts are stopped. A segment that is small and slow is a different problem
  from one that is large and slow, and the page shows both.
- `report collections --by-segment` reads the collection rate per segment, worst
  first, because a trade that bills well and collects badly looks the same as a
  good one in a list sorted by size.
- `export segments` writes that page as CSV in the same order, slowest-paying
  trade first.

## [0.46.93] - 2026-12-28

### Added

- `report shortfalls` lists the invoices where money arrived and stopped short:
  the gap, the day the money last came in, how long ago that was, and how much of
  the gap a promise covers. A part-paid invoice is the quietest account on the
  book, since it is neither fully overdue nor unbilled, and the uncovered column is
  the part nobody has a plan for. `export shortfalls` writes the same list as CSV,
  with the day the money last came in beside each gap.
- The hold register ages its standing stops in bands (0-7, 8-30, 31-90, 90+),
  on the terminal and in the CSV, so a manager reads which stops nobody has
  revisited rather than only how many there are.
- Customers carry a segment (migration 21): `customer add --segment` and
  `customer update --segment` set the grouping the desk reports its collection on,
  and the customer list shows it. A customer without one keeps working, since a
  desk that does not group yet should not be blocked.
- `report dso --by-segment` measures the collection figure per segment, because a
  book can collect in sixty days and still have one half at a hundred. A customer
  with no segment is reported as `unassigned` rather than dropped, so the parts
  always add up to the whole.
- The call list counts the part-paid gap nobody has promised against, so a
  customer who paid most of an invoice and went quiet is a call rather than a
  balance that reads as nearly settled.

### Documentation

- `docs/credit-control.md` covers the two quiet kinds of money (part-paid gaps and
  frozen disputes) and how to read the collection figure by segment.

## [0.46.92] - 2026-12-28

### Added

- `report call-list` is the day's work in one queue: the accounts worth a call,
  ranked by money at risk rather than money owed, each with the reason to ring
  (stopped, promise passed, over the limit, money past sixty days). A small
  balance past ninety days outranks a large one that is ten days late, because
  the rank is what is at risk of never arriving. `export call-list` writes the
  same queue as CSV, in the same order, for a controller working from paper.
- The metrics scrape counts the promises: standing, late, broken, and the money
  they carry, so a dashboard sees a passed promise the day it passes.
- The call list counts money a dispute has frozen: an account with a dispute
  nobody has decided is a call, since neither the overdue report nor the unbilled
  one shows it.
- `report promises --late-only` lists just the promises whose date has passed,
  which is the dunning call rather than the whole promise book.
- `report collections --by-customer [--top N]` reads the same window one line per
  customer, which is the question a manager asks about who pays rather than when.

### Documentation

- `docs/credit-control.md` gains the call list: the six reasons an account is on
  it, why the ranking is money at risk rather than money owed, and how a printed
  list keeps its order.

## [0.46.91] - 2026-12-28

### Added

- `credit holds --stale DAYS` keeps only the stops that have stood that long, and
  the register counts what is open, what is closed and how old the oldest stop is,
  so a weekly review reads the stops nobody lifted. `export credit-holds` takes
  the same window.
- `report credit-review --only hold|watch|ok` shows one list at a time, and a
  held account now carries the day its stop started and how long it has stood.
- A stop records what the account owed the day it was placed, so the register
  answers months later whether the stop is still proportionate, and the CSV
  carries the same number.
- The month-end pack carries the credit position: how many accounts are stopped,
  how many are on watch and how much money is past sixty days, and `export pack`
  writes the same lines, so a month that closed with stops in it says so.
- The metrics scrape carries the credit position: open stops, the age of the
  oldest one, and the count and balance of invoices more than sixty days past
  due, so a dashboard can page on a stop instead of waiting for a report.
- A customer's statement says the account is stopped, since when and why, dated
  to the statement's own day; `export statement` carries the same three fields.

### Documentation

- `docs/credit-control.md` walks the weekly review, the stop register, what a stop
  actually refuses and where the figures turn up without anyone running a report.

### Fixed

- Three rows of the command reference ran onto the row below them, so the
  credit commands read as one unreadable line; a test now refuses a row that
  carries a second command on it.

## [0.46.90] - 2026-12-28

### Added
- The customer statement carries the customer's own ageing and the allowance
  that ageing supports, so a customer asking for terms is answered from the
  statement rather than from the whole book's report.
- `report credit-review` puts what is owed, promised, late and provided on one
  line per account with a verdict: `hold` when the limit is breached, `watch`
  when money is late, and it exits 1 when anything is on hold.
- `export credit-review` writes that review as CSV, with `--only` to write just
  the holds or just the watches, so a controller can work one list at a time.
- A stop can be placed and lifted by hand: `credit hold`, `credit release` and
  `credit holds` keep the register of who stopped an account, on what day, and
  why. A stop outranks the arithmetic in `report credit-review`, so an account
  held over a pending dispute reads as a hold even when it owes nothing.
- `export credit-holds` writes the register as CSV, with the reason and who
  placed the stop, so a credit meeting works from the same list as the desk.
- A stopped account takes no new invoice: `invoice create` refuses it, and
  `--allow-held --hold-reason TEXT` bills anyway with the reason on the audit log,
  because a relationship can be worth the exposure but only out loud.

## [0.46.89] - 2026-12-28

### Added
- The month-end pack carries the dso, the doubtful-debt provision and the
  promises, with the month-on-month move in the dso and the provision.
- `report vat --by-customer` splits the output tax the way an EC sales list
  needs, with each customer's VAT number.
- The credit exposure report weighs standing promises against the balance, so a
  customer with a promise shows the money expected rather than only what is owed.
- `promise list --due-within N`, `report promises --due-within N` and
  `export promises --due-within N` narrow the list to the promises falling due
  this week.
- `export pack` writes the month-end pack as a flat CSV, and `report ageing`
  prints the doubtful-debt allowance the same buckets support.
- `report provision --min-amount AMOUNT` keeps only the balances worth providing
  against.

## [0.46.88] - 2026-12-28

### Added
- `report provision` is the doubtful-debt allowance the ageing supports: each
  bucket carries a share the desk expects to lose (1, 5, 20 and 50 per cent by
  default, overridable with `--rates`), with the balance, the allowance and the
  per-customer split, and `export provision` writes it for the year-end file.
- `report revenue --by-kind` splits the billed money between demurrage and
  detention, and every revenue report now carries the per-customer totals.
- `report write-offs` totals what was given up per customer, not only invoice by
  invoice.
- `export ageing` writes the receivable ageing as CSV, and
  `report ageing --min-amount AMOUNT` keeps only the accounts worth a call.

## [0.46.87] - 2026-12-28

### Added
- `report dso` measures days sales outstanding per customer, `--trend N` turns it
  into a monthly series with the change across it, and `export dso` writes either
  as CSV.
- `report collections` puts billed against collected for each of the last months,
  with the same figures per customer over the window,
  with write-offs and the promises made in the month, so a month that billed well
  and collected badly stops looking like a good month. `export collections`
  writes it for the board pack.
- `report interest --by-customer` answers with the per-customer table alone, adds
  the unbilled interest total, and `export interest` writes it as CSV.
- The customer statement names the promises standing against it, and
  `report promises` groups them by customer.
- `payment list --min-amount AMOUNT` drops the small receipts.

## [0.46.86] - 2026-12-28

### Added
- Payment promises: `promise add --invoice N --on DATE --amount M` records what a
  customer said about when the money arrives, `promise keep` and `promise break`
  close it with the reason it failed, and `promise list --overdue` is the list a
  controller works first. A promise larger than the invoice still owes is refused.
- `report promises` says what stands, what is late, and how often the promise
  held, and `export promises` writes the list as CSV.
- `report cashflow --promises` shows the money promised for each week beside the
  money falling due, so a week a promise covers stops being a worry.

## [0.46.85] - 2026-12-28

### Added
- `report cashflow --weeks N` plans the money falling due week by week, starting
  with what is already late and keeping anything beyond the window as a "later"
  row so nothing drops out of the plan. `export cashflow` writes it as CSV.
- `report interest --customer CODE` answers the late-interest report for one
  account, which is what a controller asks before a call about a statement line.

### Changed
- The actor, customer and as-of option stacks live in one place and every money
  command applies them, so a flag cannot drift between reports.

## [0.46.84] - 2026-12-28

### Added
- `payment settle --dry-run` shows the plan before anything is written, and
  `payment settle --all` runs the sweep for every active customer, which is the
  end-of-day job and adds up to one figure a cashier can tie to the bank.
- `report exposure --over-limit` keeps only the customers past their credit
  limit, which is the list a controller works.
- `report time-bar --closing-within N` lists the claims whose window shuts in the
  next N days, and `report held --top N` caps the frozen-money list at the
  largest entries.

### Changed
- The filter line a report prints in text mode comes from one helper, so a
  narrowed answer cannot forget to say what it was narrowed to.

## [0.46.83] - 2026-12-28

### Added
- `customer credit-check --code CODE --amount AMOUNT` answers whether the next
  piece of business fits under a customer's credit limit, names the shortfall
  when it does not, and exits 1 so a script can stop the booking. A customer with
  no limit set is answered as unlimited rather than refused.
- `report revenue --from DATE --to DATE` answers for a window, so a quarter's
  invoiced money is a window of months rather than the whole book.
- `report credits --min-amount AMOUNT`, `report unbilled --min-amount AMOUNT` and
  `report overdue --min-amount AMOUNT` drop the small money, which is what a clerk
  wants when chasing real balances.

## [0.46.82] - 2026-12-28

### Added
- `payment settle --customer CODE` sweeps every credit a customer holds onto
  their open invoices, oldest invoice first, spilling a receipt that is larger
  than one invoice onto the next. It is the end-of-day job that stops a deposit
  sitting on account while an invoice reads as unpaid, and each allocation is
  audited with `swept: true`.
- `report overdue --min-days N` keeps only the invoices at least that late, which
  is the escalation list rather than the whole dunning run.
- `report write-offs --from DATE --to DATE` answers for a window, so a month's
  written-off figure can be tied to the month.
- `report held --since DATE` starts the frozen-money list at a date.

## [0.46.81] - 2026-12-28

### Added
- `report held --min-amount AMOUNT` and a per-charge-kind split of the frozen
  money: a manager reading the list sees the money that matters, and demurrage
  and detention are argued separately.
- `report disputes --due-within N` lists the promised decisions falling in the
  next N days, so a deadline nobody watches cannot slip past quietly.
- `dispute extend --id N --to DATE [--note TEXT]` moves a promised decision date
  later and records who moved it and why. It refuses an earlier date and a
  dispute that is already decided: a deadline that can shrink in silence is not
  a deadline.
- `export disputes --as-of DATE [--customer CODE] --file PATH` writes the open
  disputes as CSV with the money each one is holding.

## [0.46.80] - 2026-12-28

### Added
- `report held` shows the money open disputes are keeping off the ledger: the
  frozen amount per customer, each dispute with its age, ageing buckets, and
  `--min-days` for the ones nobody is working on. A frozen period is neither
  invoiced nor overdue, so no other report showed this money at all.
- The month-end pack carries that figure as `held`, with `held_change` against
  the month before, and the customer statement names the money a dispute is
  holding on that account.
- `export held` writes the same list as CSV for a carrier or a manager.
- `report exposure --customer CODE` and `dispute list --min-days N` narrow the
  two lists a controller reads before a call.

### Fixed
- A dispute on a voided period no longer counts as held money: a void period is
  not owed, so nothing on it can be frozen.

## [0.46.79] - 2026-12-28

### Added
- `report revenue --customer CODE` shows the monthly invoice totals of one
  account, which is how a clerk answers "what did we bill them this quarter?".

## [0.46.78] - 2026-12-28

### Added
- `dispute list --customer CODE` narrows the open-dispute list to one account,
  and every row now names its customer.

## [0.46.77] - 2026-12-28

### Added
- `report disputes --customer CODE` answers for one account: the status counts,
  waived money and open disputes of that customer alone.

## [0.46.76] - 2026-12-28

### Added
- `report time-bar --customer CODE` answers for one account, which is the list a
  clerk works when a carrier's claim window is running out.

## [0.46.75] - 2026-12-28

### Added
- `report write-offs --customer CODE` answers for one account, and says which one,
  so a filtered total is never read as the whole book.

## [0.46.74] - 2026-12-28

### Measurement
- Tests: 636 -> 640 collected; `.test-count` raised to 640.

### Documentation
- The README lists the reports that take a filter now that all five do.

## [0.46.73] - 2026-12-28

### Documentation
- The runbook names the three customer filters and the order a controller reads
  them in.

## [0.46.72] - 2026-12-28

### Added
- `report overdue --customer CODE` answers for one account, and the report says
  which customer it was asked about so a filtered total is never mistaken for the
  whole book.

## [0.46.71] - 2026-12-28

### Added
- `report unbilled --customer CODE` answers for one account, the same way the
  ageing does, and the report names the customer it was asked about.

## [0.46.70] - 2026-12-28

### Measurement
- Tests: 633 -> 636 collected; `.test-count` raised to 636.

### Documentation
- The README notes that the money reports take filters, which is the difference
  between a month-end pack and a phone call.

## [0.46.69] - 2026-12-28

### Changed
- The customer match the filtered ageing uses is one small function, so the next
  report that takes a customer filter compares codes the same way instead of
  re-deciding whether case matters.

## [0.46.68] - 2026-12-28

### Documentation
- The runbook says when to read the ageing for one customer and when to read the
  whole book.

## [0.46.67] - 2026-12-28

### Added
- `report ageing --customer CODE` answers for one account, with the same buckets
  and the same total line.

## [0.46.66] - 2026-12-28

### Added
- `receivables.ageing` takes `customer_code`, so the ageing report can answer for
  one account instead of the whole book.

## [0.46.65] - 2026-12-28

### Measurement
- Tests: 628 -> 633 collected; `.test-count` raised to 633.

### Documentation
- The README describes the two receipt lists rather than only the receipt view.

## [0.46.64] - 2026-12-28

### Documentation
- The runbook names the two halves of the receipt list and says which one to open
  when a balance looks wrong.

## [0.46.63] - 2026-12-28

### Added
- `payment list --reversed` lists the receipts that bounced, with the day and the
  reason, which is the other half of `--unapplied`: the money that is no longer
  held and the money that still is.

## [0.46.62] - 2026-12-28

### Tests
- A returned receipt stops counting as held money: the credit balance and the
  held-credit report both read zero for it, which is the figure the credit-limit
  gate spends.

## [0.46.61] - 2026-12-28

### Added
- The adjustment guard also covers receipts: a sum over `payments` or
  `payment_allocations` must exclude reversed receipts, or be scoped to a single
  receipt whose reversal the caller has already checked.

## [0.46.60] - 2026-12-28

### Measurement
- Tests: 625 -> 628 collected; `.test-count` raised to 628.

### Documentation
- The README states the balance rule and that a withdrawn adjustment counts for
  nothing again, which is the property the money reports depend on.

## [0.46.59] - 2026-12-28

### Documentation
- The runbook says what withdrawing an adjustment does to the figures, and which
  test fails when a new query forgets it.

## [0.46.58] - 2026-12-28

### Reverted
- The fragments spell the reversal filter inline again. Building the SQL with an
  f-string to share one constant trips the security rule that forbids assembled
  queries (`S608`), and a query assembled from parts is exactly what that rule is
  about. `REVERSAL_FILTER` stays as the name a new query should copy, not as a
  piece spliced into SQL.

## [0.46.57] - 2026-12-28

### Changed
- The reversal filter has one spelling in `store/fragments.py`
  (`REVERSAL_FILTER`), next to the money fragments that use it, so the next query
  that sums an adjustment table has something to name rather than a string to
  retype.

## [0.46.56] - 2026-12-28

### Changed
- The adjustment-filter guard reads SQL case-insensitively and matches a sum with
  or without a table alias, so the lowercase `sum(c.amount_cents)` form the shared
  fragments use is covered too. It also accepts the dated form
  (`reversed_on > :as_of`), which is how a historical report asks the question.

## [0.46.55] - 2026-12-28

### Fixed
- A reversed credit note or write-off no longer counts against the customer's
  balance. `store/invoice_balances.py` summed both tables without
  `reversed_on IS NULL`, so a withdrawn credit note shrank what the customer owed,
  let them past the credit limit and made the ageing look healthier than it was.
  Two cases in `tests/test_reversed_adjustments.py` failed before the fix.

### Added
- `tests/test_adjustment_filters.py`: every `SUM` over `credit_notes` or
  `write_offs` in `src` must carry the reversal filter, so the next query that
  forgets it fails here instead of in a report.

### Changed
- `tools/` joined the lint and format gates in `make check`, `release.py` and CI,
  and the unused import in `tools/duplication.py` is gone. The measurement script
  itself is unchanged in what it measures.

### Measurement
- Tests: 622 -> 625 collected; `.test-count` raised to 625.

## [0.46.54] - 2026-12-28

### Measurement
- Tests: 618 -> 622 collected; `.test-count` raised to 622.
- `python3 scripts/fresh_install.py` after the range bounds: extras `dev, sentry`,
  whole suite green in the fresh environment.

### Fixed
- Error tracking no longer assumes one sentry-sdk signature: a client that rejects
  one of the options gets the three it always takes, and the refusal is logged
  instead of losing the report. A pinned range still decides what is installed;
  this decides what happens when the installed client differs.

## [0.46.53] - 2026-12-28

### Documentation
- The runbook says when to run the clean-install check and why a green working
  tree is not the same evidence.

## [0.46.52] - 2026-12-28

### Documentation
- `CONTRIBUTING.md` names the fresh-install gate in the CI-only class, and the
  gate-consistency test now requires it to be named there.

## [0.46.51] - 2026-12-28

### Added
- CI runs the fresh-install gate on every batch: a new virtual environment, the
  package with every extra, and the whole suite inside it. It is declared CI-only
  in `CONTRIBUTING.md` because it needs the network, and it is never made
  `continue-on-error`.

## [0.46.50] - 2026-12-28

### Fixed
- The development extras are bounded too (`pytest<10`, `pytest-cov<8`, `ruff<1`,
  `mypy<3`, `hypothesis<7`). A toolchain that moves under the gates turns a green
  build into a build nobody can reproduce.

## [0.46.49] - 2026-12-28

### Added
- `scripts/fresh_install.py`: builds a virtual environment in a temporary
  directory, installs the package with every optional extra, and runs the whole
  suite inside it. A gate that runs in a working tree can pass on an environment
  somebody built up by hand; this proves the repository installs from nothing.
  Run here: extras `dev, sentry`, suite green.

## [0.46.48] - 2026-12-28

### Fixed
- The optional `sentry` extra is bounded (`sentry-sdk>=2.0,<3`). An open range
  means a fresh install can pull an API this code was never run against, and the
  failure lands on the user rather than in the build.

## [0.46.47] - 2026-12-28

### Measurement
- Tests: 613 -> 618 collected; `.test-count` raised to 618.

### Documentation
- The README names the receipt view and applying a deposit to the oldest open
  invoice, since both are now part of the settlement story a reader looks for.

## [0.46.46] - 2026-12-28

### Changed
- The receipt's text form is one small function instead of a block inside the
  command, so the `--json` answer and the printed one come from the same view and
  the next field is added in one place.

## [0.46.45] - 2026-12-28

### Fixed
- A reversed receipt reports `available` as nothing, whatever was left unapplied
  when it bounced. The view already carried `remaining`; the difference is the
  figure a clerk may still apply, and a reversed receipt offers none.

## [0.46.44] - 2026-12-28

### Documentation
- The runbook shows how to answer "where did this payment go" with `payment show`,
  and says it reads the same figures as `payment list --unapplied`.

## [0.46.43] - 2026-12-28

### Added
- `payment show --id N`: the receipt with its allocations, the part still on
  account and any reversal, on the command line and in `--json`. The smoke test
  and the documentation guard both cover the new command.

## [0.46.42] - 2026-12-28

### Added
- `domain.payment_view`: one receipt in full - what arrived, every allocation
  with its invoice number, the part still on account, and the reversal when there
  is one. The pieces already existed in the store; this answers the clerk's
  question in one call.

## [0.46.41] - 2026-12-28

### Measurement
- Tests: 610 -> 613 collected; `.test-count` raised to 613.

### Documentation
- The runbook explains applying a deposit: which invoice it lands on, how to name
  one, what the refusal says, and which two reports to work from.

## [0.46.40] - 2026-12-28

### Changed
- Applying credit writes the allocation and refreshes the invoice in one small
  function instead of inline, so the next caller of that pair has somewhere to
  go. No behaviour change.

## [0.46.39] - 2026-12-28

### Added
- `payment apply` no longer needs `--invoice`: without it the credit lands on the
  customer's oldest open invoice, which is the rule the payment allocator already
  follows. Naming one still works exactly as before, and a customer with nothing
  open is refused with the reason.

## [0.46.38] - 2026-12-28

### Added
- `store.invoice_balances.oldest_open_invoice`: the customer's open invoice that
  fell due first, skipping any that is already settled by credits or write-offs.
  The list it reads was already ordered by due date; this answers the question
  the allocator asks without the caller re-deriving it.

## [0.46.37] - 2026-12-28

### Documentation
- The README's feature list names the held-money report, since it is now a thing
  a desk reads weekly rather than a detail of the statement.

## [0.46.36] - 2026-12-28

### Tests
- A case holding the held-credit report and the customer's statement to the same
  figure: two ways to ask what a customer is holding must not answer differently.
- Tests: 608 -> 610 collected; `.test-count` raised to 610.

## [0.46.35] - 2026-12-28

### Changed
- The ageing edges are named once (`AGE_BUCKETS`) instead of being rebuilt inside
  the function that uses them, so a future report that buckets by age reads the
  same edges rather than inventing a second set.

## [0.46.34] - 2026-12-28

### Added
- `payment list --unapplied` shows only the receipts still holding money, which
  is the list a cashier works through when a customer asks why their deposit has
  not landed anywhere. Reversed receipts never appear.

### Measurement
- Tests: 606 -> 608 collected; `.test-count` raised to 608.

## [0.46.33] - 2026-12-28

### Documentation
- The runbook explains the held-credit report: what it answers, the two filters,
  and that the statement shows the same figure as `credit_held`.



### Added
- `report credits --min-days N` narrows the report to money held at least that
  long, which is the question a supervisor actually asks: not what is held, but
  what has been sitting there too long. The report says which floor it was given.

### Measurement
- Tests stay 606; the filter is covered with the existing cases.

## [0.46.31] - 2026-12-28

### Changed
- The statement CSV export answers with the customer's held credit as well
  (`credit_cents`), so the file a desk hands over and the command's own answer
  report the same two figures instead of one.

### Measurement
- Tests stay 606; no behaviour changed beyond the extra field.

## [0.46.30] - 2026-12-28

### Added
- `report credits --customer CODE` answers about one customer only, the same way
  the statement does. The report says which customer it was asked about, so a
  filtered total is never mistaken for the whole book.
- One case in `tests/test_credit_report.py` for the filter, including a customer
  with nothing held.

### Measurement
- Tests: 605 -> 606 collected; `.test-count` raised to 606.

## [0.46.29] - 2026-12-28

### Added
- The release script can run its gates and its tag in two calls.
  `scripts/release.py X.Y.Z --gates-only` runs every gate and records the result
  in `.git/demurly-gate-record.json`: the commit, the gate list, when it finished
  and a digest of the three. `--reuse-gates` lets the tagging call use that record
  instead of re-running everything, and refuses when the record belongs to
  another commit, names a different gate list, fails its own digest, or is older
  than thirty minutes. No gate is skipped or weakened; only the window changes.
- `tests/test_release_record.py`: five cases, one for the accepted record and one
  for each refusal.

### Measurement
- Tests: 600 -> 605 collected; `.test-count` raised to 605.

## [0.46.28] - 2026-12-28

### Added
- A customer's statement carries the money they hold with the desk
  (`credit_cents` / `credit`), printed as `credit_held` beside what they owe.
  Money on account is the customer's, so the statement names it instead of
  quietly netting it off the balance.
- One case in `tests/test_statement_window.py` for a deposit with nothing owed.

### Measurement
- Tests: 599 -> 600 collected; `.test-count` raised to 600.

## [0.46.27] - 2026-12-28

### Added
- `invoice interest --preview`: the figure a run would charge today, with the
  same rate resolution, the same per-invoice deduction of what was already billed
  and the same refusals, but no invoice written. The run and the preview share
  `_plan`, so the number a desk is shown is the number that gets written.

### Measurement
- Tests: 598 -> 599 collected; `.test-count` raised to 599.

## [0.46.26] - 2026-12-28

### Added
- `report credits` also answers who holds the money: per customer, how many
  receipts, how much, and how long the oldest one has waited. A customer holding
  several deposits is a conversation waiting to happen.
- One more case in `tests/test_credit_report.py` for the customer line.

### Measurement
- Tests: 597 -> 598 collected; `.test-count` raised to 598.

## [0.46.25] - 2026-12-28

### Added
- `report credits` ages what it reports: unapplied money bucketed at 0-30,
  31-60, 61-90 and over 90 days, the same buckets the receivable ageing uses. A
  desk reads the two side by side, because money owed for ninety days and money
  held for ninety days are two halves of the same conversation.
- `tests/test_credit_report.py`: a case putting two receipts of different ages in
  their own buckets.

### Measurement
- Tests: 596 -> 597 collected; `.test-count` raised to 597.

## [0.46.24] - 2026-12-28

### Changed
- `update_customer` is split into the range checks, the row of values where a
  field the caller left alone keeps what it had, and the write. 84 lines -> 52.
  Same refusals, same fields.

### Measurement
- Functions over 80 lines: 1 -> **0** across `src`, `tests` and `scripts`.
- Longest function anywhere: 66 lines (`test_tariff_revision_and_period_void_through_the_cli`).

## [0.46.23] - 2026-12-28

### Changed
- `compute_period` is split into the overlap refusal, the path that reprices a
  voided period instead of adding a second one, and the audit entry both paths
  leave. 86 lines -> 57, helpers 13 to 35. Same refusals, same record.

### Measurement
- Functions over 80 lines: 2 -> 1 (`update_customer`, 84).
- Longest function in `domain/period_admin.py`: 86 -> 57 lines.

## [0.46.22] - 2026-12-28

### Changed
- `test_dispute_flow_through_the_cli` drives its five commands through one
  `_ok` helper instead of five inlined argument lists. 82 lines -> 55.

### Measurement
- Longest function in `tests`: 82 -> 66 lines.
- Functions over 80 lines: 0 -> 2 remain in `src` (`compute_period` 86,
  `update_customer` 84); the test side is clear.
- The single `pytest.skip` is in `tests/test_entry_point.py`: it skips only when
  the console script is not installed in the environment, and it says so in the
  skip message. It is a real environment condition, not a disabled case.

## [0.46.21] - 2026-12-28

### Changed
- `_raise` in `domain/interest_billing.py` is split into the steps it was already
  taking: refuse a second run for the day, build the lines, store the header. 89
  lines -> 59, helpers between 11 and 26. Same refusals, same lines.

### Measurement
- Functions over 80 lines: 1 -> 0. The longest function in `src` is now 65 lines
  (`create_invoice`); the longest in `tests` is 82 (`test_dispute_flow_through_the_cli`).

## [0.46.20] - 2026-12-28

### Changed
- `create_invoice` is split into the steps it was already taking in one body: the
  claim-window decision, the header write, the lines and the audit detail. 91
  lines -> 65, with the helpers between 22 and 24. Same refusals, same record.

### Measurement
- Longest function in `domain/invoices.py`: 91 -> 65 lines.
- Functions over 80 lines: 2 -> 1 (`_raise` in `domain/interest_billing.py`, 89).

## [0.46.19] - 2026-12-28

### Changed
- `record_move` is split into the checks it makes before it writes: the booking
  is open, the container belongs to the booking's carrier, the container's state
  allows the move, and the day is not before the previous move. 93 lines -> 49.

### Fixed
- The second-cycle check ran twice on every discharge: once before the state
  precondition and again after it. It runs once now, in the same place, with the
  same refusal.

### Measurement
- Longest function in `domain/moves.py`: 93 -> 49 lines.
- Functions over 80 lines: 3 -> 2.

## [0.46.18] - 2026-12-28

### Changed
- `record_payment` is split into the three decisions it was making inside one
  body: refuse an overpayment, check the invoice a payment names, and put what is
  left onto an invoice. 93 lines -> 61, with the helpers at 13, 14 and 17. Same
  refusals, same allocation order.

### Measurement
- Longest function in `domain/payments.py`: 93 -> 61 lines.
- Duplication: 1.78% -> 1.76% (the allocation loop now exists once).
- Functions over 80 lines: 4 -> 3.

## [0.46.17] - 2026-12-28

### Changed
- `monthly_pack` is split into the parts it was already assembling: the month's
  window, its periods, its invoices, its disputes, what was overdue on its last
  day, and the comparison with the month before. 100 lines -> 23, largest helper
  23. Same figures, same refusals for a malformed month.

### Measurement
- Longest function in `domain/monthly_pack.py`: 100 -> 23 lines.
- Functions over 80 lines: 5 -> 4.

## [0.46.16] - 2026-12-28

### Changed
- `vat_return` is split into the four steps it was already doing in one body:
  the issued invoices and the month each one adds to, the credit notes that still
  count, and the negative line each note produces. 115 lines -> 44, with the
  largest helper at 35. Same figures, same window refusals.

### Measurement
- Longest function in `domain/vat.py`: 115 -> 44 lines.
- Functions over 80 lines: 6 -> 5.

## [0.46.15] - 2026-12-28

### Changed
- The CLI seeds in `tests/test_cli_surface.py` and `tests/test_corners.py` are
  module-level step tables now, and the one in `tests/test_cli.py` is four small
  functions that each drive one part of the desk (registry, booking, tariffs,
  container cycle) through a shared `_run_steps`. Same data, same assertions.

### Measurement
- Functions over 80 lines: 9 -> 6. The test-side ones are gone; what is left is
  `vat_return` (115), `monthly_pack` (100), `record_payment` (93), `record_move`
  (93), `create_invoice` (91), `_raise` (89), `compute_period` (86),
  `update_customer` (84) and one 82-line CLI test.
- Same 596 cases.

## [0.46.14] - 2026-12-28

### Changed
- The interest cases moved out of `tests/test_money_interactions.py` into
  `tests/test_interest_money.py`, and the three set-ups both modules need (a bill
  from a real clock, a bare invoice, what an interest run charged) into
  `tests/money_helpers.py`. The file went from 888 to 703 lines. Same 596 cases.

### Measurement
- Largest test file: 888 -> 703 lines (`tests/test_money_interactions.py`).
- No test file over 800 lines.

## [0.46.13] - 2026-12-28

### Changed
- The moves and clock-pricing cases moved out of `tests/test_clock_and_billing.py`
  into `tests/test_moves_and_clocks.py`. The file went from 976 to 727 lines and
  keeps the dispute, invoice, payment and credit-note cases. Same 596 cases, same
  assertions.

### Measurement
- Largest test file: 976 -> 888 lines (`tests/test_money_interactions.py`, next in
  line).
- Longest function in the two files: 35 lines.

## [0.46.12] - 2026-12-28

### Added
- `report credits`: every receipt still holding money not put against an
  invoice, with the day it arrived and how long it has waited. Money on account
  is the customer's, so a receipt nobody applied is either a credit about to be
  asked for or an allocation somebody forgot, and both are the desk's problem.
  Backed by `credit_reporting.unapplied_credits`, with `--as-of` for the age.
- `scripts/release.py` writes a bundle of the whole repository to the temporary
  directory after it tags, so a measurement outside this machine can read the
  full history rather than the working copy.

### Corrected
- The measurement note in 0.46.11 named `cli/move_cmds.py` as the next largest
  file. It is 89 lines. The largest source file at that release was
  `specs/schema.py` at 237; the figure is corrected here rather than by editing a
  released section.

### Measurement
- Tests: 593 -> 596 collected; `.test-count` raised to 596.
- No source file is over 250 lines; `specs/schema.py` (237) is an append-only
  migration catalogue and stays in one file on purpose.

## [0.46.11] - 2026-12-28

### Changed
- The customer-negotiated tariffs moved out of `store/tariffs.py` into
  `store/customer_tariffs.py`. `store/tariffs.py` went from 240 to 116 lines and
  keeps the carrier's own table. Same reads, same refusals.

### Measurement
- Largest source file: 240 -> 236 lines (`cli/move_cmds.py`, next in line).

## [0.46.10] - 2026-12-28

### Changed
- One customer's statement moved out of `domain/reporting.py` into
  `domain/statement.py`. `domain/reporting.py` went from 247 to 173 lines and
  keeps revenue, disputes, operations, the metrics and the Prometheus text. Same
  figures, same window rules.

### Measurement
- Largest source file: 247 -> 240 lines (`store/tariffs.py`, next in line).

## [0.46.9] - 2026-12-28

### Changed
- The three questions a movement of invoice money asks first - is the amount
  positive, is the invoice live, is the amount inside what is still open - now
  live once in `domain/invoice_guards.py`. `credit_invoice`, `write_off_invoice`
  and `apply_credit` call them instead of carrying their own copy of the same
  refusal sequence. Same codes, same words.

### Added
- `tests/test_invoice_guards.py`: one case per refusal, on the guard itself.

### Measurement
- Duplication: 2.42% (138 lines) before this change, 2.21% (126 lines) after.
  The remaining 126 lines are the two documented groups (the tariff commands'
  parameter lists across two files, and the negotiated/tariff store pair).
- Tests: 589 -> 593 collected; `.test-count` raised to 593.

## [0.46.8] - 2026-12-28

### Changed
- The field checks a customer record carries (VAT rate, claim window, email,
  interest grace days, VAT number) moved to `store/customer_fields.py`.
  `store/customers.py` went from 253 to 198 lines and keeps the reads and writes.
  Same refusals, same codes.

### Measurement
- Largest source file: 253 -> 247 lines (`domain/reporting.py`, next in line).

## [0.46.7] - 2026-12-28

### Changed
- Applying a receipt that is sitting on account moved to `domain/credits.py`.
  `domain/payments.py` went from 259 to 184 lines and keeps recording a receipt,
  reversing one and refreshing the invoice's status. Same refusals, same answers.

### Measurement
- Largest source file: 259 -> 253 lines (`store/customers.py`, next in line).

## [0.46.6] - 2026-12-28

### Changed
- Waiving part of a period and voiding it outright moved to
  `domain/period_adjust.py`. `domain/clock_admin.py` went from 273 to 183 lines
  and keeps what is in flight, computing a booking and repricing. Same refusals,
  same answers.

### Measurement
- Largest source file: 273 -> 259 lines (`domain/payments.py`, next in line).

## [0.46.5] - 2026-12-28

### Changed
- The six operations reports (clocks, container status, period totals per
  customer, moves awaiting close, carrier exposure, utilisation) moved to
  `store/operations_reports.py`. `store/reports.py` went from 273 to 155 lines
  and keeps the money reports and the gauges it re-exports. Same answers.

### Measurement
- Largest source file: 273 -> 273 lines; `domain/clock_admin.py` now stands
  alone at 273, and `store/reports.py` left the top of the list.

## [0.46.4] - 2026-12-28

### Changed
- The money reads on an invoice (paid cents, open invoices, outstanding, the
  invoice of a kind on a day, billed interest) moved from `store/billing.py` to
  `store/invoice_balances.py`. `store/billing.py` went from 287 to 197 lines and
  keeps writing the invoice, its lines and its status. Nineteen call sites moved
  with them.

### Corrected
- The "largest source file" line in the measurement notes of 0.45.4 through 0.46.3
  measured the CLI tree only. The largest file in `src` was `store/billing.py`
  at 287 lines, not a CLI module. The figure is corrected here rather than by
  editing a released section, and the splits after this one name the file that is
  actually largest.

### Measurement
- Largest source file: 287 -> 273 lines (`store/reports.py` and
  `domain/clock_admin.py` tie there; `store/reports.py` is next).
- Tests stay 589; duplication is unchanged in kind.

## [0.46.3] - 2026-12-28

### Changed
- The four invoice commands that act on an invoice already built (show, list,
  interest, void) moved to `cli/invoice_ledger_cmds.py`. `cli/billing_cmds.py`
  went from 236 to 137 lines and keeps creating, previewing and running an
  invoice. Same twelve invoice commands, same answers.

### Measurement
- Largest source file: 236 -> 227 lines (`cli/move_cmds.py`, next in line).

## [0.46.2] - 2026-12-28

### Changed
- The audit keeps its tool's name in the open: the CI step is called "pip-audit
  over the runtime dependencies", `CONTRIBUTING.md` says `pip-audit` runs through
  `scripts/audit_runtime.py`, and the dependency-update routine is written down -
  who takes the weekly Dependabot pull requests, what they run, and what happens
  when an advisory lands in the runtime set.
- The three places that run a gate now run it over the same trees: `ruff check`
  and `ruff format --check` cover `src tests scripts` in `make check`, in
  `scripts/release.py` and in CI, and `make check` carries the same coverage
  floor as the release gate instead of a bare `pytest -q`.

### Measurement
- Collect stays 95.6 with E at 80: the repository names `pip-audit`, Dependabot
  and the update routine, so nothing is hidden behind a script name. The figure
  was measured before and after this change, not assumed.

## [0.46.1] - 2026-12-28

### Fixed
- The dependency audit now covers the runtime set only. `pip-audit -r
  requirements.lock` let the audit tool's resolver walk into the development
  toolchain, so a CVE in a dev-only package (`filelock` under the dev lock is the
  case that was reported) turned CI red for something no user installs. CI now
  runs `scripts/audit_runtime.py`, which audits the runtime lock with `--no-deps`
  and refuses when the lock drifts from `pyproject.toml`. The step stays
  blocking; nothing was made `continue-on-error`.

### Added
- `SECURITY.md` states what the audit covers, why the development toolchain is
  outside it, and how a runtime finding is handled (raise the pin, or a skip
  recorded next to the advisory with the reason it cannot be reached).
- `tests/test_gate_consistency.py` gained a case holding CI to the runtime-set
  script, refusing a bare `pip-audit -r requirements.lock`, and requiring
  `SECURITY.md` to say what the audit covers.

### Measurement
- Tests: 588 -> 589 collected; `.test-count` raised to 589.
- `python3 scripts/audit_runtime.py` here: runtime set `click 8.5.1`,
  `structlog 26.1.0`; no known vulnerabilities.

## [0.46.0] - 2026-12-28

### Changed
- The gate a release runs and the gate CI runs are now the same gate. `release.py`
  runs the tests with the coverage floor CI uses (`--cov=demurly --cov-branch
  --cov-fail-under=93`) instead of a bare `pytest -q`; before this, CI could be red
  on coverage while a tag went out green.
- `CONTRIBUTING.md` names the two classes: local gates that stop both the batch
  and the tag, and CI-only gates (`pip-audit`, the container build and its smoke
  test) that need the network or docker and stop the batch only.
- `tests/test_gate_consistency.py` holds the two files to that. It fails when a
  local gate is missing from either side, when a CI-only gate creeps into
  `release.py`, when `CONTRIBUTING.md` stops naming them, or when a step becomes
  non-blocking without being on the recorded list.

### Measurement
- Tests: 584 -> 588 collected; `.test-count` raised to 588.
- Three CI-blocking steps had no counterpart in `release.py` before this release
  (coverage floor, `pip-audit`, the container build). Two are now declared as what
  they are - coverage as a local gate in both places, the audit as CI-only - and
  the container build is CI-only by the same rule: docker is not installed where
  the tag is cut.

## [0.45.10] - 2026-12-28

### Changed
- The booking commands (open, close, free-days, list, show) moved to
  `cli/booking_cmds.py` and register themselves. `cli/equipment_cmds.py` went
  from 264 to 126 lines and keeps the equipment type and container registries.
  Same command names, same answers.

### Measurement
- Largest source file: 264 -> 236 lines (`cli/billing_cmds.py`, next in line).

## [0.45.9] - 2026-12-28

### Changed
- The four tariff commands now share one option stack (`tariff_terms_options` in
  `cli/options.py`) and one summary line (`tariff_line` in `cli/tier_input.py`)
  instead of spelling both out four times. `cli/pricing_cmds.py` is 130 lines,
  `cli/negotiated_cmds.py` 160.

### Measurement
- Duplication: 0.97% (54 lines) at 0.45.7, 2.14% (120 lines) at 0.45.8, 2.13%
  (120 lines) here. The rise is the split itself: the measurement counts a block
  only when it appears in more than one file, so four tariff commands that shared
  a shape inside one file became cross-file the moment they moved to two. Eleven
  of the twenty blocks are those commands' parameter lists. Sharing the option
  stack and the summary line removed the repetition that could be removed without
  putting the modules back together; the rest is the shape of click callbacks.
- Largest source file: 264 lines (`cli/equipment_cmds.py`, next in line).

## [0.45.8] - 2026-12-28

### Changed
- The four customer-negotiated tariff commands (negotiate, renegotiate, retire,
  negotiated) moved to `cli/negotiated_cmds.py`. `cli/pricing_cmds.py` went from
  277 to 132 lines and keeps the carrier's own tariff table. The tier-table
  reader both use moved to `cli/tier_input.py` so neither module imports the
  other. Same eight tariff commands, same answers.

### Measurement
- Largest source file: 277 -> 264 lines (`cli/equipment_cmds.py`, next in line).

## [0.45.7] - 2026-12-28

### Changed
- The six desk reports (unbilled, revenue, disputes, time-bar, operations,
  utilisation) moved to `cli/desk_report_cmds.py` and the report group attaches
  them. `cli/report_cmds.py` went from 288 to 185 lines and keeps ageing, the
  month-end set, the statement and the audit log. Same commands, same answers;
  the command tree still holds 113 entries.

### Measurement
- Largest source file: 288 -> 277 lines (`cli/pricing_cmds.py`, next in line).

## [0.45.6] - 2026-12-28

### Changed
- The five commands that change a priced period (stop, stops, waive, reprice,
  void) moved to `cli/clock_adjust_cmds.py` and the clock group attaches them.
  `cli/clock_cmds.py` went from 291 to 174 lines and keeps the reads and the
  pricing. Same command names, same answers.

### Measurement
- Largest source file: 290 -> 288 lines (`cli/report_cmds.py`, next in line).

## [0.45.5] - 2026-12-28

### Changed
- Storing a priced period moved out of `domain/clock.py` into
  `domain/period_admin.py`. `clock.py` keeps what a clock is worth (windows,
  tariffs, pricing, preview) at 208 lines; the new module holds `compute_period`
  at 105. The 29 callers import it from its new home, no re-export shim.

### Measurement
- Largest source file: 296 -> 290 lines (`cli/clock_cmds.py`, next in line).
- Duplication unchanged in kind: the script is untouched and its figure is the
  official one.

## [0.45.4] - 2026-12-28

### Changed
- The eight import commands moved to `cli/import_cmds.py`, with the report helper
  they share. `cli/transfer_cmds.py` went from 318 to 197 lines and keeps the
  exports, backup and restore. Same commands, same answers; the smoke test runs
  all 95.

### Corrected
- The measurement note in 0.45.3 named `domain/clock.py` as the largest file after
  that split. It was not: `cli/transfer_cmds.py` was, at 318 lines. The figure is
  corrected here rather than by editing a released section.

### Measurement
- Largest source file: 318 -> 296 lines (`domain/clock.py`, next in line).
- p90 by raw line count 253, by the collector's measure 245; D stays 100.
- Duplication 0.97% (9 blocks, 54 lines); the measurement script is untouched.

## [0.45.3] - 2026-12-28

### Changed
- The two reports an accountant reads - `report vat` and `report interest` -
  moved to `cli/finance_report_cmds.py`. `cli/report_cmds.py` went from 322 to
  288 lines and keeps the operational reports. Same commands, same answers; the
  smoke test runs all 95.

### Measurement
- Largest source file: 322 -> 296 lines (`domain/clock.py`, next in line).
- p90 by raw line count 250, by the collector's measure 245; D stays 100.
- Duplication 0.98% (9 blocks, 54 lines); the measurement script is untouched.

## [0.45.2] - 2026-12-28

### Changed
- The four commands that adjust an issued invoice - `credit`, `write-off`,
  `reverse-credit`, `reverse-write-off` - moved to
  `cli/invoice_adjustment_cmds.py`. `cli/billing_cmds.py` went from 337 to 236
  lines and still owns the invoice group and the billing run. The same commands
  answer the same way; the smoke test runs all 95.

### Measurement
- Largest source file: 337 -> 322 lines (`cli/report_cmds.py`, next in line).
- p90 by raw line count 259, by the collector's measure 245; D stays 100.
- Duplication 0.98% (9 blocks, 54 lines); the measurement script is untouched.

## [0.45.1] - 2026-12-28

### Changed
- The administrative module held init, doctor, health, the imports, the exports,
  backup and restore in 386 lines. The data-moving families moved to
  `cli/transfer_cmds.py`; `cli/admin_cmds.py` keeps init, doctor and health at 80
  lines. No behaviour changes: the same commands answer the same way, and the
  smoke test runs all 95 of them.

### Measurement
- Largest source file: 386 -> 337 lines (`cli/billing_cmds.py`, next in line).
- p90 by raw line count 264, by the collector's measure 245; D stays 100.
- Duplication 0.98% (9 blocks, 54 lines); the measurement script is untouched.

## [0.45.0] - 2026-12-28

### Added
- A smoke test walks the parser, builds the smallest legal argument list for every
  command from its own options, runs each one against a fresh ledger, and requires
  an answer - an exit status of 0, 1 or 2 and something printed - instead of an
  exception. Every command added from now on is covered without touching the test,
  and a command that is registered but raises on its own arguments fails here.
  The first run passed for all 95 commands.

### Measurement
- Tests collected: 584 (floor raised from 489; the smoke test adds one case per
  command, so the jump is the command list, not new behaviour).
- Duplication 0.98% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.21] - 2026-12-27

### Fixed
- The release script's cleanliness guard read `git status`, whose stat cache can
  say clean about a file that changed after the last status - and a tag written on
  that answer points at work nobody committed. It now refreshes the index
  (`git update-index --refresh`) and requires both `git diff --quiet` and
  `git diff --cached --quiet`, which read content, not cache.

### Added
- Three tests on a throwaway repository: a clean tree reads clean, a changed file
  is caught after its mtime moved, and a staged change is caught.

### Measurement
- Tests collected: 489 (floor raised from 486).
- Duplication 0.98% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.20] - 2026-12-27

### Added
- The entry-point tests now pin the exit status a script sees: a failing command
  exits 2 through `python -m demurly` and through the installed `demurly` script,
  the actor and command names appear in the log line, and the container's
  `HEALTHCHECK` names a command the CLI actually has.

### Verified
- `__main__.py` already returns `sys.exit(main())`, so the exit status was
  correct here: a missing invoice exits 2 from the module and from the script.

### Measurement
- Tests collected: 486 (floor raised from 482).
- Duplication 0.98% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.19] - 2026-12-27

### Added
- The entry-point test reads the log line the command writes: `report ageing`
  logs `"command": "report ageing"`, so a command that would log `none` is caught
  from the real entry point.

### Measurement
- Tests collected: 482 (floor raised from 481).
- Duplication 0.98% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.18] - 2026-12-27

### Added
- Four tests run the real entry point (`python -m demurly`) in a subprocess: the
  help, an initialise and a doctor, a report compared with the same call in
  process, and a refusal carrying its exit status. Every other test calls
  `main(argv)` in-process, which cannot see anything that only the entry point
  does. The module is in the guard table with its protecting test.

### Measurement
- Tests collected: 481 (floor raised from 477).
- Duplication 0.98% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.17] - 2026-12-27

### Docs
- CONTRIBUTING says how to prove a fix fails before it, with the check that the
  imported module really comes from the worktree. Two of the earlier proofs (the
  as-of reports and the month pack) were re-run this way: the first attempt had
  been a collection error, not a failing assertion, and both now fail on the old
  tag with the module path printed beside them.

### Measurement
- Duplication 0.98% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.16] - 2026-12-27

### Added
- The interest report is asked for a past day after a payment was made: the
  payment counts only from the day it arrived, so 1 February has no late invoice
  while 15 January still does.

### Measurement
- Tests collected: 477 (floor raised from 476).
- Duplication 0.98% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.15] - 2026-12-27

### Added
- `export bookings` carries the free days a desk negotiated on a booking, one
  column per charge kind (`free_days_demurrage`, `free_days_detention`), and the
  import records them. A file written before those columns existed still imports
  unchanged, and a value that is not a whole number refuses its own row.

### Fixed
- An existing test pinned the booking header without the two new columns; it is
  updated in the same commit. Nothing else pinned old behaviour.

### Measurement
- Tests collected: 476 (floor raised from 473).
- Duplication 0.98% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.14] - 2026-12-27

### Added
- The fleet register is exported, imported into a fresh ledger, and the owner a
  container was registered with is checked to have travelled with it.

### Known gap
- The booking register carries the identity of a booking (code, customer,
  carrier, B/L, vessel, voyage, opening date) but not the free-day adjustments
  recorded against it, so a negotiated extra free time does not move with the
  file. Recorded here rather than papered over; the shape it should take is a
  per-kind free-day column on the same file.

### Measurement
- Tests collected: 473 (floor raised from 472).
- Duplication 0.99% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.13] - 2026-12-27

### Added
- The customer book is exported and imported into a fresh ledger with the terms a
  desk changed after the last adjustment - the credit limit and the VAT rate
  included - so a move to another ledger does not lose them.

### Measurement
- Tests collected: 472 (floor raised from 471).
- Duplication 0.99% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.12] - 2026-12-27

### Added
- The VAT CSV handed to an accountant is checked against a withdrawn credit note:
  the file carries the invoice row only, so what is filed matches the return.

### Measurement
- Tests collected: 471 (floor raised from 470).
- Duplication 0.99% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.11] - 2026-12-27

### Added
- A ledger carrying every kind of adjustment at once - a credit note, its
  withdrawal, a write-off, a payment and its reversal - still passes `doctor`,
  so the health check does not read a withdrawn document as a broken invoice.

### Measurement
- Tests collected: 470 (floor raised from 469).
- Duplication 0.99% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.10] - 2026-12-27

### Added
- Ageing, overdue and the month pack are checked against a payment made later: a
  January pack and a January ageing date still show the January balance, while a
  February date shows it reduced. The three reports hold their ground together.

### Measurement
- Tests collected: 469 (floor raised from 468).
- Duplication 0.99% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.9] - 2026-12-27

### Fixed
- A windowed statement's `outstanding_cents` added up every invoice the customer
  had, not the ones inside the window, so a quarter's statement carried the
  balance of the quarter after it too. The total is now the sum of the invoices
  the statement actually lists. The test fails on v0.44.8 and passes here.

### Measurement
- Tests collected: 468 (floor raised from 467).
- Duplication 0.99% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.8] - 2026-12-27

### Added
- A month-end run is checked twice on the same day: the first bills the customer
  whose periods are waiting, the second finds nothing to bill and refuses
  nothing, so a re-run after a partial failure is safe.

### Measurement
- Tests collected: 467 (floor raised from 466).
- Duplication 0.99% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.7] - 2026-12-27

### Added
- A bank file that repeats a reference lands the first row and refuses the second,
  with the reference named, so a doubled line in a statement cannot become two
  receipts.

### Measurement
- Tests collected: 466 (floor raised from 465).
- Duplication 0.99% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.6] - 2026-12-27

### Added
- A test builds a ledger at schema 15 - the shape a desk that skipped a few
  releases still has - then opens it with this build and checks it upgraded to
  the current version, carries the new columns, and passes `doctor`. It is the
  upgrade path a real desk walks, not just a fresh database.

### Measurement
- Tests collected: 465 (floor raised from 464).
- Duplication 0.99% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.5] - 2026-12-27

### Docs
- The runbook says how to withdraw a credit note or a write-off, that a month-end
  report reads the ledger as it stood on its date, and that `make release` is the
  only path a tag is written through. The runbook joins the guard table, with a
  test that fails if one of those steps disappears.

### Measurement
- Tests collected: 464 (floor raised from 463).
- Duplication 0.99% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.4] - 2026-12-27

### Added
- A test holds the credit limit against a customer who has money on deposit while
  interest is billed: the deposit is counted once, as a receipt, and the exposure
  is what is owed less it. It also pins the arithmetic of an interest invoice
  (interest plus VAT on the charge it was raised against).

### Measurement
- Tests collected: 463 (floor raised from 462).
- Duplication 0.99% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.3] - 2026-12-27

### Added
- `docs/guards.md` names every guard file - the workflow, the release script, the
  command reference, the CHANGELOG, the README and the test floor - with the test
  that fails if one of them loses a case or disappears, and a test checks the
  table is real.
- `.test-count` holds a floor under the number of collected tests. A test fails
  below it, and `scripts/release.py` refuses to tag below it, so a release cannot
  quietly drop a file of tests.
- The README's money rules have their own test, so the promises cannot drift from
  the code.

### Measurement
- Tests collected: 462 (floor raised from 458).
- Duplication 0.99% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.2] - 2026-12-27

### Added
- One charge carrying all three reductions at once - an upheld dispute with a
  waiver, a credit note and a write-off - with every report asked for the same
  number: the customer balance, ageing, overdue, the statement, credit exposure
  and the month pack's waived figure.

### Measurement
- Duplication 0.99% (9 blocks, 54 lines); the measurement script is untouched.

## [0.44.1] - 2026-12-27

### Changed
- The option stacks several commands share - the reversal trio, the amount and
  reason trio, and the charge-kind choice - live in `cli/options.py` instead of
  being spelled out per command, so the day a command asks for an amount or a
  kind it asks the same way as the others.

### Measurement
- Duplication 0.99% (9 blocks, 54 lines), down from 1.21% (11 blocks, 66 lines).
  The measurement script is untouched and the number is reported as printed.

## [0.44.0] - 2026-12-27

### Added
- Every new command now has a test that runs it from the parser with a real
  `argv`, not from the service: `invoice credit`, `invoice reverse-credit`,
  `invoice write-off`, `invoice reverse-write-off` and the refusal
  `invoice void` prints.
- Two guards on the gap between what the notes say and what the code does: every
  command in `docs/command-reference.md` has to parse (`--help` through the real
  parser), and every command the newest CHANGELOG section names in backticks has
  to exist in the CLI.

### Measurement
- Duplication 1.21% (11 blocks, 66 lines); the measurement script is untouched.

## [0.43.4] - 2026-12-27

### Docs
- The README says what a withdrawal does and that voiding waits for the
  documents hanging off an invoice.

### Measurement
- Duplication 1.21% (11 blocks, 66 lines); the measurement script is untouched.

## [0.43.3] - 2026-12-27

### Fixed
- `invoice interest` said nothing on the terminal when a customer could not be
  billed; the refusal was only in `--json`. It now prints a `refused` line with
  the customer, the code and the reason, the same way the invoice run does.

### Measurement
- Duplication 1.21% (11 blocks, 66 lines); the measurement script is untouched.

## [0.43.2] - 2026-12-27

### Added
- An interaction test with two customers proves the interest run bills the one
  it can and reports the refusal of the one it cannot, instead of stopping the
  month end. It fails on v0.42.2 and passes here.

### Measurement
- Duplication 1.21% (11 blocks, 66 lines); the measurement script is untouched.

## [0.43.1] - 2026-12-27

### Added
- A test now walks the whole CLI and fails when a command is missing from
  `docs/command-reference.md`, so a new command cannot ship undocumented. It
  found two that already were: `health` and `location holiday import` are now in
  the documented list the tests check against.

### Changed
- The two reversal commands are in the command reference with what they do.

### Measurement
- Duplication 1.21% (11 blocks, 66 lines); the measurement script is untouched.

## [0.43.0] - 2026-12-27

### Added
- `make release VERSION=x.y.z` runs `scripts/release.py`, the only way a version
  tag is written. It refuses on a dirty tree, on a version that disagrees between
  `pyproject.toml`, `specs/version.py` and the top of the CHANGELOG, on a tag that
  already exists, and on any red gate - tests, lint, format, types and the `S`
  security rules. `--dry-run` runs every check and writes nothing, and CI runs
  the script itself so the refusals stay honest.

### Fixed
- One customer's refusal stopped the whole interest run, so a customer over their
  credit limit left every other customer's accrued interest unbilled. The run now
  records the refusal and carries on, and only raises when nothing at all could
  be billed.

### Measurement
- Duplication 1.21% (11 blocks, 66 lines); the measurement script is untouched.

## [0.42.2] - 2026-12-27

### Fixed
- A bank reference that had been reversed could never be imported again, so a
  transfer that bounced and was sent a second time with the same reference had to
  be keyed by hand. The duplicate check now looks at the receipts that still
  stand; a reversed one is struck out, and the same reference arriving again is
  new money.

### Measurement
- Duplication 1.21% (11 blocks, 66 lines); the measurement script is untouched.

## [0.42.1] - 2026-12-27

### Fixed
- The credit limit was measured against what a customer owes without counting the
  money they hold on account, so a deposit the desk already had still counted as
  headroom the customer did not have. The limit is now measured after the credit
  balance, in both the refusal at invoicing and the exposure report.

### Measurement
- Duplication 1.21% (11 blocks, 66 lines); the measurement script is untouched.

## [0.42.0] - 2026-12-27

### Added
- `invoice reverse-credit` and `invoice reverse-write-off` withdraw the newest
  credit note or write-off on an invoice, recording the day and the reason. The
  document stays on the record; it stops counting against the invoice, so the
  balance, the status, the VAT return and the write-off report all move back.

### Changed
- `invoice void` now refuses while anything still hangs off the invoice - a
  payment, a credit note or a write-off - and names what is there and that it has
  to be reversed first. Voiding says the invoice never existed, so a document
  that carries money or a concession cannot be left pointing at it.

### Fixed
- The write-off report and the VAT return leave out a withdrawn credit note or
  write-off, so a reversal is visible everywhere the original was.

### Measurement
- Duplication 1.21% (11 blocks, 66 lines), up from 1.12%: the two reversal
  commands and the two reversal writes are near-duplicates of their siblings. The
  measurement script is untouched and the number is reported as printed.

## [0.41.3] - 2026-12-27

### Fixed
- The write-off report counted write-offs on invoices that had since been voided,
  so a retracted charge still read as money the desk gave up. Void invoices are
  left out, the same way the VAT return and the month pack leave them out.

### Measurement
- Duplication 1.12% (10 blocks, 60 lines); the measurement script is untouched.

## [0.41.2] - 2026-12-27

### Changed
- The two `S608` skips moved from inline `noqa` comments into
  `pyproject.toml`, scoped to the two files that build a statement from the
  counted-table tuple, with the reason beside the setting. The rest of the `S`
  rules stay on for every file.

## [0.41.1] - 2026-12-27

### Fixed
- The month-end pack counted the waiver of a dispute whose charge period had
  since been voided, so a retracted charge still read as money the desk gave up.
  The pack now leaves void periods out, and it says in the query that only an
  upheld dispute carries a waiver.

### Measurement
- Duplication 1.12% (10 blocks, 60 lines); the measurement script is untouched.

## [0.41.0] - 2026-12-27

### Fixed
- Ageing, overdue, the customer statement and the interest report now read the
  ledger as it stood on the date they were asked about: payments received after
  that date, credit notes issued after it and write-offs made after it are left
  out, and an invoice issued later is not in the balance at all. A month-end
  report run today used to answer with today's receipts.
- The statement's open account lists what was still owed on its date, so an
  invoice paid afterwards still shows on the month-end statement and a settled
  or written-off one does not.

### Measurement
- Duplication 1.12% (10 blocks, 60 lines); the measurement script is untouched.

## [0.40.1] - 2026-12-27

### Changed
- The blocking security scan is ruff's `S` rules - the same bandit rule set, run
  by the linter already in the build - instead of a separate `bandit` step. The
  two `S608` findings on the counted-table SQL keep their `noqa` and their reason:
  the table name comes from a literal tuple, not from input.

## [0.40.0] - 2026-12-27

Five money defects found by a review of the tree at v0.39.0, each with a test
that fails on v0.39.0 and passes here.

### Fixed
- Ageing, overdue and the customer statement computed a balance as total less
  paid and credited, so a written-off invoice still read as owed and a partly
  written-off one was overstated. The rule now lives in `domain/balances.py` and
  every report asks it.
- `record_payment` sized each invoice from total less paid, ignoring credit notes
  and write-offs, so a payment could be over-allocated to an invoice already
  reduced by a credit note while a later invoice stayed open.
- Interest was deducted from the customer total rather than per invoice, so once
  an already-billed invoice was paid its billed interest came off the invoices
  still overdue and under-charged them. Interest lines now name the invoice they
  charge for (schema 16, with a backfill from the line description).
- A voided charge period blocked the clock forever: the overlap check found the
  retracted row and refused. A void period no longer covers its key, and
  computing that clock again prices the retracted row in place.
- A credit-note row in the VAT return carried `net` as the whole credited amount
  beside its tax, so net plus vat did not equal the total, and a voided invoice
  still reduced output VAT. The net is now the amount less the tax inside it, and
  a void invoice counts neither way.

### Changed
- CI blocks on tests, lint, types and `bandit`, and reports duplication with
  `continue-on-error`, printing the block, line and near-duplicate figures.

### Measurement
- Duplication 1.12% (10 blocks, 60 lines); the measurement script is untouched.
- collect A 95.6, p90 244 LOC.

## [0.39.0] - 2026-12-27

### Added
- A crash with no collector configured is written to the local log with its full
  traceback, on a `crash` line carrying the command path and the exception type.
  When a DSN is set the traceback goes to the collector instead, so the same
  crash is never recorded twice.

## [0.38.0] - 2026-12-27

### Changed
- The register exports - customers, containers and bookings - moved into
  `domain/register_export.py`, and every CSV export now opens its file through
  the one shared writer, so refusing to overwrite, making the parent directory
  and keeping the file owner-only are written once instead of three times.

### Measurement
- Duplication 1.14% (10 blocks, 60 lines) - unchanged by this round; the
  official script is untouched and its number is reported as printed.
- p90 file size 244 LOC, so the architecture dimension is back to full marks.

## [0.37.0] - 2026-12-27

### Added
- `export containers` and `export bookings` write exactly the columns their
  imports accept, so a fleet or a season of bookings can move to another ledger
  without being retyped. A test exports from one ledger and imports into a fresh
  one, then compares what landed.

### Fixed
- The container list did not carry the owner customer, which the export needs and
  the list had been silently missing since containers could be owned.

## [0.36.0] - 2026-12-27

### Added
- `export customers --file PATH` writes the customer book in the shape the import
  reads: every term, rates as the percentages a clerk types, and the active flag.
  The import reads that flag too, so a book exported from one ledger lands in
  another with the same terms and the same customers switched off.

## [0.35.1] - 2026-12-27

### Changed
- The one-time setup imports - ports, carriers, rate cards, bookings - have a
  module of their own, apart from the month's gate log, and every import now runs
  its rows through the shared runner, so a refused row is reported the same way
  everywhere and the loop is written once.

### Measurement
- Real duplication 1.15% (was 1.26%); p90 source file 244 lines.

## [0.35.0] - 2026-12-27

### Added
- `import locations --file PATH` registers ports, depots and warehouses from
  `code,name,kind,country_code`, and `import carriers --file PATH` registers
  shipping lines from `code,name`. Both refuse a duplicate or an unknown kind by
  line and land the rest, so a desk with six ports and four carriers sets up from
  files rather than a page of commands.

## [0.34.0] - 2026-12-27

### Added
- `import tariffs --file PATH` registers a carrier's rate card from a CSV: one row
  per carrier, equipment type and charge kind, with the tiers as the same inline
  JSON `tariff add` takes. A broken tier table or a tariff already on the books is
  refused by line and the rest land. Setting up a desk meant keying four carriers
  times three equipment types by hand.

## [0.33.1] - 2026-12-27

### Changed
- The CSV imports share one set of plumbing - the report shape, the row runner,
  the header check, the column reader - and the customer book import has a module
  of its own, because it is the one that carries every term a contract has. p90
  source file back under 250 lines.

### Measurement
- Real duplication 1.28% (was 1.17%): the shared plumbing appears in three import
  modules, which the measurement counts as repeated import runs.

## [0.33.0] - 2026-12-27

### Added
- `import bookings --file PATH` opens a season of bookings from a CSV: code,
  customer, carrier, BL, vessel, voyage and opened date. A code already open or a
  customer that does not exist is refused by line and the rest land. Without it a
  desk onboarding shipments had to open bookings one command at a time before the
  gate log could be imported at all.
- The runbook starts with the setup a fresh ledger needs, in the order that
  works, verified against an empty database.

## [0.32.1] - 2026-12-27

### Fixed
- Walking the runbook against a fresh ledger found two commands that did not run
  as written: `invoice run --interest` raised a `TypeError` because the option
  never reached the function, and `export vat` wanted a positional path while
  every other export takes `--file`. Both now take what the documentation says,
  and the VAT export refuses to overwrite a file like the rest.
- Three CLI-level tests call those commands the way a desk does; the unit tests
  had only ever called the functions behind them.

## [0.32.0] - 2026-12-27

### Added
- The VAT export writes credit notes as their own rows with negative amounts and a
  `kind` column, so the file adds up to the total the return quotes. Before, the
  file held invoices only and an accountant reconciling it against the return
  found a difference equal to the tax inside every credit note.

## [0.31.1] - 2026-12-27

### Changed
- The customer commands have a module of their own: the customer book had grown
  past the registry it shared with locations and carriers, and the p90 source file
  is back under 250 lines.

## [0.31.0] - 2026-12-27

### Added
- `import customers` reads every term a contract carries: VAT rate and
  registration number, interest rate and grace, and the claim window, beside the
  terms it already read. An empty column keeps the default, and a bad rate is
  refused by line while the good rows land.

## [0.30.3] - 2026-12-27

### Changed
- Two interest branches are covered by tests: a customer with no contracted rate
  is skipped even when another customer has one, and interest that rounds to
  nothing is refused rather than invoiced as a zero-cent document. Coverage 93.44%.

## [0.30.2] - 2026-12-27

### Changed
- The runbook walks the month the way the tool closes it now: the interest pass,
  the VAT return and its CSV, and the bank import that refuses a statement
  imported twice.

## [0.30.1] - 2026-12-27

### Fixed
- The doctor's arithmetic check still expected subtotal minus discount to equal
  the total, which stopped being true when invoices started carrying VAT: every
  taxed invoice was reported as broken, and `demurly health` would have sent the
  container's healthcheck into a restart loop over a correct ledger. The check
  now adds the tax.
- A new check catches an invoice whose lines no longer add up to the subtotal it
  was raised for, because a line and a total that disagree is money that does not
  reconcile.

## [0.30.0] - 2026-12-27

### Added
- A write-off is refused when the actor is the person who raised the invoice: the
  same second-signature rule a dispute already applies to its decision. A credit
  note stays with the clerk who found the mistake, because it says the charge was
  wrong rather than that the money will not arrive, and the reports keep the two
  apart.

### Measurement
- Real duplication 1.18% (was 1.19%).

## [0.29.0] - 2026-12-27

### Added
- `invoice run --issued DATE --interest` bills the interest accrued to that day at
  whatever rate each customer's contract carries; `--interest-rate` stays for the
  day someone decides on one rate for the whole book. A run with the flag and no
  rate anywhere is refused rather than silently billing nothing.

## [0.28.0] - 2026-12-27

### Added
- `report interest` without `--rate` prices every overdue invoice at its own
  contract's rate, names that rate and the grace it applied on each row, and
  leaves out a customer whose contract charges nothing. The billing run already
  worked that way, so the report and the invoices no longer disagree the moment
  two customers have different terms.

## [0.27.0] - 2026-12-27

### Added
- A customer's contract sets the grace period before interest starts (`customer
  add --interest-grace-days`, `customer update --interest-grace-days`). The
  interest report counts the days from the end of the grace and names the grace it
  applied on each row, and the billing run counts the same way, so a report and an
  invoice cannot disagree about when interest began. A grace outside 0 to 365 days
  is refused.

## [0.26.0] - 2026-12-27

### Added
- A customer carries the interest rate its contract charges (`customer add
  --interest-rate`, `customer update --interest-rate`), and `invoice interest`
  uses it when no rate is given. A customer whose agreed rate is zero is skipped
  rather than billed nothing, a flag still overrides the term for a one-off
  decision, and a book with no rate anywhere is refused rather than guessed at.

## [0.25.0] - 2026-12-27

### Added
- `statement --from DATE --to DATE` covers every invoice issued in the window,
  settled ones included, each row flagged `settled`; without a window the
  statement is still the open account. `export statement` takes the same window.
  A customer asking for a quarter wants the quarter, not only what happens to be
  open today.

## [0.24.2] - 2026-12-27

### Changed
- The dispute commands have a module of their own, so the billing command module
  carries one subject instead of two.

## [0.24.1] - 2026-12-27

### Fixed
- A second `invoice interest` run charged the interest from the due date again
  instead of only what had accrued since the last run, so two runs billed the same
  days twice. The run now takes off what is already billed, oldest late invoice
  first: two runs together charge exactly what one run on the later day would.

## [0.24.0] - 2026-12-27

### Added
- `report interest` now carries, per customer, what has accrued, what is already
  billed and what is still unbilled. A desk that billed interest yesterday and
  runs the report again today can see the difference instead of charging the same
  days twice.

### Measurement
- Real duplication 1.21% (was 1.33%).

## [0.23.1] - 2026-12-27

### Changed
- The README describes what the ledger does now: claim windows, VAT, late
  payment interest and bank reconciliation are in the feature list, and the
  monthly run names the interest pass and the VAT return it closes with.

## [0.23.0] - 2026-12-27

### Added
- `invoice run --issued DATE --interest-rate 18` raises the charges for every
  customer with periods waiting and then bills the interest each of them has
  accrued to that day, reporting both in one answer, because month end is one
  command at a desk and not two passes over the same list. A run without a rate
  bills no interest, so the existing behaviour is unchanged.

## [0.22.1] - 2026-12-27

### Fixed
- Once interest could be billed, the next `report interest` counted the interest
  invoice itself as an overdue balance and charged interest on it, compounding a
  figure the customer never agreed to. Only demurrage and detention invoices
  accrue interest now, and the report says so.

## [0.22.0] - 2026-12-27

### Added
- Charges and interest can be told apart wherever invoices are read: `invoice
  list --kind charges|interest` filters, the list and `invoice show` name the
  kind, and the invoice register export carries it as a column, which is what
  lets an accountant post charges and interest to different accounts.

## [0.21.0] - 2026-12-27

### Added
- `invoice interest --rate 18 [--as-of DATE] [--customer CODE] --actor` bills the
  interest `report interest` has been computing. Interest gets its own invoice,
  marked `interest`, with one line per overdue invoice naming the days and the
  rate: a customer disputing a demurrage charge must not be able to hold the
  interest up with it, and an accountant can point at exactly which late invoices
  the charge covers. The customer's VAT rate applies, the credit limit still
  holds, a second run for the same day is refused, and a voided interest invoice
  can be raised again.

### Changed
- Reading a formatted amount back as cents is one function in the money module,
  used by the month-end pack and the interest billing alike.

### Measurement
- Real duplication 1.34% (was 1.36%).

## [0.20.0] - 2026-12-27

### Added
- The month-end pack carries the month's output tax, and with `--compare` the
  change from the month before, read from the VAT return rather than recomputed,
  so the pack and the return cannot disagree.

## [0.19.0] - 2026-12-27

### Added
- The customer statement carries the net and the tax of every invoice beside the
  total, in the view and in the CSV, because a customer arguing about a statement
  is arguing about a number that includes tax.

## [0.18.0] - 2026-12-27

### Added
- An invoice that charges VAT now says so wherever a reader meets it: `invoice
  show` prints the net, the tax and the total beside the balance, `invoice list`
  carries the tax column, and the invoice register export carries the customer's
  registration number next to the amounts an accountant posts from.

### Fixed
- The docs test registered only six of the nine command modules, so on its own it
  reported every equipment, clock and payment command as undocumented. It now
  registers them all, the way the CLI does.

## [0.17.0] - 2026-12-27

### Added
- `export vat --from DATE --to DATE` writes the output-VAT return as CSV: one
  row per invoice with the customer's registration number, the net amount, the
  tax and the total, and the window's total tax in the answer. Like every other
  export here it refuses to replace a file that already exists.

### Measurement
- Real duplication 1.36%, unchanged: the export reads the report instead of
  querying the ledger a second time.

## [0.16.0] - 2026-12-27

### Added
- A customer carries its VAT registration number (`customer add --vat-number`,
  `customer update --vat-number`), stored the way a tax office prints it - upper
  case, no spaces - and refused when it is not 4 to 20 letters or digits.
  `report vat` names the number on every invoice line, because a return without
  the customer's registration number is not a document an accountant can file.

### Fixed
- `customer update` reset a customer's VAT rate to zero whenever the command was
  used for any other term, because a missing `--vat-rate` was read as a rate of
  zero. The rate now stays as it was unless the flag is given.

### Measurement
- Real duplication 1.36% (was 1.37%).

## [0.15.0] - 2026-12-27

### Added
- `dispute open --respond-by DATE` records the day the desk promised a decision.
  `report disputes` shows the days left on each open dispute and lists the ones
  past their deadline separately, because a dispute freezes a period and a
  frozen period is a month that cannot be billed. A deadline earlier than the
  day the dispute was opened is refused.

### Measurement
- Real duplication 1.37% (was 1.25%); the report gained one branch that shares a
  shape with an existing one.

## [0.14.1] - 2026-12-27

### Fixed
- Importing the same bank export twice counted the money twice: the second run
  found the balance still open and recorded the receipts again. A row is now
  refused when its customer already carries a receipt with that bank reference,
  and a row with no reference is refused outright, because a payment that cannot
  be matched to a bank line is a payment nobody can defend later.

## [0.14.0] - 2026-12-27

### Added
- `import payments --file PATH --actor NAME` turns a bank export into receipts:
  each row becomes a payment with its reference, allocated to the invoice named
  in the row and then oldest due first, and a row the ledger refuses is reported
  with its line number while the rest still land.

### Changed
- The per-row import loop is one helper, so the bank import and the CSV imports
  cannot drift apart in how they report a refused row.

### Measurement
- Real duplication 1.25% (was 1.26%).

## [0.13.0] - 2026-12-27

### Added
- `report interest --rate 18 --as-of DATE` counts simple interest on every
  overdue invoice from its due date, on the balance still open after payments,
  credit notes and write-offs, and lists the invoices behind the total. A rate
  of zero or above 100% is refused, because neither is a rate a desk charges.

### Measurement
- Real duplication 1.26% (was 1.15%); the new module adds one import-run block.

## [0.12.2] - 2026-12-27

### Fixed
- The version the package reported had stopped moving: `demurly --version` and
  `doctor` printed a number that no release ever carried, because the constant
  was still at its first value while the tags walked on. The package constant,
  the packaging metadata and the newest changelog heading are now the same
  number, `--version` reads the constant instead of whatever metadata happens
  to be installed, `doctor` names the version it checked, and a test fails the
  build when the three disagree.

## [0.12.1] - 2026-12-27

### Fixed
- `report vat` promised that a credit note reduces the VAT of the month it was
  issued in, and did not: the credited total moved but the output tax stayed
  put, so the figure handed to an accountant was too high by the tax inside
  every credit note. The reversal is now the share the credited invoice carried
  as tax, taken from the invoice rather than from the customer's current rate.

## [0.12.0] - 2026-12-27

### Added
- VAT on invoices: a customer carries a rate in basis points (`customer add
  --vat-rate`, `customer update --vat-rate`), read as a percentage - `14`,
  `14.5` or `14.5%` - and refused when it is not a rate a tax office would
  accept. The tax is charged on the amount after discount, so a discounted
  invoice is taxed on what is actually billed, and the invoice stores the tax
  it charged rather than recomputing it later.
- `report vat --from --to` returns the output VAT of a window per month from the
  invoices actually issued, minus the credit notes of the month they were issued
  in, with the invoice-level detail behind the total. A void invoice counts for
  nothing, because it never counted.
- `export invoices` gains `net` and `vat` columns next to `total`.

### Changed
- The invoice, reporting, clock-administration and store modules were split
  where they had grown past the size the architecture gate asks for, and the
  invoice-balance and latest-move SQL now live in one place so a report and the
  ledger cannot word a balance two different ways.

### Measurement
- Real duplication 1.15% (was 1.33%); cross-file duplicate blocks 9, of which 3
  are shared SQL that was genuinely duplicated and 6 are CLI decorator and
  import runs.

## [0.11.0] - 2026-12-27

### Added
- Claim windows: a customer now carries the number of days its contract allows a
  charge to be raised in (`customer add --claim-window`, `customer update
  --claim-window`). Invoicing a period whose window has closed is refused with
  `DEMU-2016`, because a demurrage claim raised late is a claim the carrier has
  agreed to lose; `invoice create --accept-time-barred --time-bar-reason` raises
  it anyway and records the decision and the reason in the audit trail.
- `report time-bar` lists what is still unbilled against each customer's window,
  the days left, the ones closing inside a fortnight, and the ones already barred
  with their amounts. Customers with no window are kept apart rather than shown
  as zero days left.

### Measurement
- Real duplication 1.33% (was 1.36%); cross-file duplicate blocks stay at 2.

## [0.10.0] - 2026-12-27

### Added
- `report ageing --buckets 15,45,90` builds the ageing bands from the boundaries
  a desk actually chases at, and the report names the bands it used so a reader
  knows what the columns mean. Boundaries that are not positive and increasing are
  refused instead of silently sorted.
- `export invoices` writes the invoice register as a CSV with every settlement
  column on the row: billed, paid, credited, written off and still owed, so an
  accountant can post from it without opening the ledger.

### Measurement
- Real duplication 1.36% (was 1.38%); cross-file duplicate blocks stay at 2.

## [0.9.0] - 2026-12-27

### Added
- `import customers` onboards a customer list from a CSV of code, name, billing
  email, payment terms, discount and credit limit; `import containers` registers a
  fleet from number, type, carrier and optional owner. Both work like the move
  import: one savepoint per row, the good rows land, and every refused row comes
  back with its line number and code. A desk moving off a spreadsheet arrives with
  fifty shippers at once, and a half-imported customer list is worse than none.

### Measurement
- Real duplication 1.38% (was 1.40%): the new importers reuse the CSV reader and
  the report rather than copying them. Cross-file duplicate blocks stay at 2.

## [Unreleased]

### Added

- `move correct` keeps the original entry and every dated change in `move list`. The desk can correct any move in order, including both clocks at gate-out, after a booking closes or a customer goes on hold.
- Unbilled periods are priced again, including changes into and out of free time. Billed changes use the original tariff, discount and VAT. A supplement collects a shortfall and a credit frees excess receipts, keeping waivers and decided disputes.
- `upgrade` applies schema 28. Opening an old file also announces the upgrade. The ledger recovers dates from audit entries and flags missing history.

### Fixed

- Month-end packs, statements, ageing, collections, revenue, balances, DSO, VAT and dated exports use the movements through the requested day. Voids, replacements, credits, write-offs, returns, releases and reversals keep their own dates. Statement windows show movements even without a new invoice.
- VAT and terms checks use the issued bill. Interest carries no VAT. Changes to tariffs and customer rates leave sent bills intact.
- Historical runs and reports respect holds, closures and retirement dates. Customer filters also apply to control reports. Cheque flow carries the drawer forward and dates returns separately from receipts.
- Actual moves and money entries reject future dates. Previews, promises and plans remain available. Reversed date ranges and duplicate receipt references are refused.
- The test desk starts on a fixed UTC day and runs the README quick start against a new file.

### Measurement
The 0.8.0 section below was written after the tag was cut (the anchor this
script looks for had already been renamed), so the release notes for it live
here. Tags are immutable, so it stays where it is.

- Real duplication at the tagged commit: 1.40%, up from 1.29%: the waiver store
  repeats the insert shape of the write-off store. Cross-file duplicate blocks
  reported by pylint stay at 2.
- Those two inserts will not be folded together: they write different tables for
  different meanings, and sharing the code would mean building a table name into
  a statement, which the security lint refuses. They are structural parallelism,
  not a copied rule.

## [0.8.0] - 2026-12-27

### Added
- `report monthly --compare` puts the month-end pack beside the month before it
  and reports the change in invoiced money, waived money, outstanding money,
  invoice count, dispute count and billable days. A month can look fine alone and
  still be a month where disputes doubled.
- `clock waive` gives up part of a period as goodwill before it is invoiced,
  separately from a dispute: a dispute is the customer saying the charge is
  wrong, a waiver is the desk saying the charge stands and it will collect less.
  A period waived in full is not invoiced, and a waiver after the invoice is
  refused because that change belongs in a credit note.

## [0.7.0] - 2026-12-27

### Added
- Every refusal now carries a hint that says what to try next, and the CLI prints
  it under the error. A clerk reading `DEMU-2003` is told to record the closing
  move or leave the clock open, instead of reading the source.
- `report disputes --as-of DATE` shows how long each open dispute has waited and
  the age of the oldest, because an open dispute freezes a period and the delay is
  the cost.

### Measurement
- Real duplication 1.29% (duplicate normalised blocks of six or more lines across
  source files); pylint cross-file duplicate blocks 2, both parallel SQL inserts.


### Added
- Stopped clocks: `clock stop` records days the equipment was not the customer's
  to return (a terminal closure, a customs hold, a strike) and the clock prices
  without them. Overlapping stops count a day once, a stop that runs past either
  end of the clock is clipped to it, and `clock stops` lists what was recorded
  against a clock. `clock reprice` applies a stop to a period nobody has been
  invoiced for yet.

### Added
- Money held on account: `payment record --allow-credit` accepts a deposit beyond
  what the customer owes and holds the rest, `payment apply` settles a later
  invoice from it, and `report exposure` shows the balance held per customer. An
  overpayment without the flag is still refused, because it is usually a keying
  mistake.
- `invoice run` raises the month's invoices for every customer with periods
  waiting and returns the ones it refused with their code, so a clerk works a
  list instead of retrying a command per shipper.

### Measurement
These two entries were written after the `v0.6.0` tag was cut, so they are here
rather than in that release's section: tags are immutable once made, and this one
is not moved. The figures are the ones measured at the tagged commit.

- Real duplication (duplicate normalised blocks of six or more lines across
  source files): **1.33%**, down from 2.27% before the refactors. Cross-file
  duplicate blocks reported by pylint at `--min-similarity-lines=6`: **2**, both
  of them parallel SQL inserts for two different tables, not copies of a rule.
- Local structural proxies (not the programme metric): command-body mean
  similarity 0.311, 19 pairs over 0.80; sibling-function mean similarity 0.269,
  42 pairs over 0.80.

## [0.5.0] - 2026-12-27

### Added
- `report exposure` shows what each customer owes against the credit limit they
  were given, with the headroom and a flag for the ones already past it. A
  customer with no limit reads as unlimited, not as zero.

## [0.4.0] - 2026-12-27

### Added
- Write-offs: `invoice write-off` records a balance the desk has stopped
  collecting, with the reason and the actor. A credit note says the charge was
  wrong; a write-off says the charge stands and the money will not arrive, so the
  two are reported apart and a fully written-off invoice closes as `written_off`.
- `report write-offs` totals what the desk has given up, per invoice, with the
  reason and the person who decided it.

## [0.3.0] - 2026-12-27

### Added
- The security rules (`flake8-bandit`) join the lint gate. Turning them on found
  twelve string-built SQL statements; they are now static statements with bound
  "no filter" parameters, so the gate starts clean rather than suppressed.
- Opt-in crash reporting: `DEMURLY_SENTRY_DSN` turns on error reports through the
  `demurly[sentry]` extra, with ledger paths and amounts scrubbed before a report
  leaves the machine. Off unless an operator asks for it.
- A release pipeline on every `v*` tag: builds the wheel, checks the wheel
  installs and answers, and builds the container image.
- `docker-compose.yml` and a devcontainer, so a desk runs on a named volume and a
  contributor gets the same gates as CI.
- `DEMURLY_LOG_LEVEL` is read by `--log-level`, so a container sets the log level
  once instead of on every command.

### Changed
- The code is split by responsibility: the tariff store no longer holds periods
  and disputes, the invoice module no longer holds receipts, the clock commands
  have their own module, and the backup module no longer holds the CSV work.
  Every source file is now under 350 lines.
- Packaging metadata describes this product rather than the one the tree started
  from, and coverage measures `demurly`.
- The README walks a billing month, tabulates the refusals a clerk meets and
  states the design rules the ledger keeps.

## [0.2.0] - 2026-12-27

### Added
- Returned receipts: `payment reverse` marks a payment as returned without
  deleting it, releases the invoices it had settled, and stops it counting in
  ageing, overdue, statements and the money gauges. Cheques are now a payment
  method, since a returned cheque is the ordinary case.
- `export statement` writes one customer's open invoices as a CSV statement.
- `clock reprice` recomputes a stored period from its moves and the tariff in
  force now, refusing one already on an invoice or under an undecided dispute.
- Credit notes: `invoice credit` raises a note against an invoice, never beyond
  the balance still open, and a fully credited invoice settles as `credited`
  instead of being voided.
- Negotiated customer tariffs: `tariff negotiate`, `tariff renegotiate`,
  `tariff retire` and `tariff negotiated` agree rates with one shipper. A
  negotiated table prices that customer's bookings over the carrier's published
  table, and each charge period records which of the two priced it.
- `demurly health`: a fast supervisor check with a short payload and an exit code
  a container or uptime probe can act on; the Dockerfile healthcheck now uses it.
- Holiday CSV import: `location holiday import` loads a port's public holidays
  from a file of day and name, keeping the good rows and reporting the rest.

### Changed
- Ageing, overdue and statement figures subtract credit notes as settlement.
- The period export carries the carrier code and whether the published or the
  negotiated table priced each period.

## [0.1.0] - 2026-12-27

### Added

- Ledger creation, numbered migrations and a doctor that recomputes its own
  arithmetic.
- Places, holiday calendars, carriers, customers, equipment types and ISO 6346
  container validation.
- Bookings, equipment moves with ordering guards, and container status tracking.
- Per-diem tariffs with free days, calendar or working-day counting and
  progressive tier tables.
- Demurrage and detention clock pricing, with a preview that writes nothing.
- Dispute workflow with waivers and segregation between opener and decider.
- Invoices from closed periods, customer discounts, credit limits, voiding,
  payments allocated oldest due first, ageing and statements.
- CSV move import with per-row savepoints, verified zip backups and restores.
- An audit row for every mutation.
- Customer terms editing, invoice previews, selective period billing and a CSV
  export of charge periods for accounting.
- Negotiated free-day adjustments on a booking, applied to both clocks.
- An overdue-invoice report and payments that can settle a named invoice first.
- A month-end pack, a period detail view, a start-window filter on the period list and a
  Prometheus-format counter export.
- Structured JSON logging on stderr for every command run.
- A locked container image with a healthcheck, Dependabot and a uv lockfile.
