# Data and egress

## What is stored

One SQLite file, named by `--db`, created with mode `0600`:

| Table | Contents |
| --- | --- |
| `locations`, `holidays` | Ports, depots and warehouses, plus their holiday calendars |
| `carriers`, `customers` | Shipping lines and the parties that pay |
| `container_types`, `containers` | Equipment types and ISO 6346 container numbers |
| `bookings` | Booking references, bills of lading, vessel and voyage |
| `moves` | Discharge, gate-out, gate-in and empty-return events |
| `tariffs` | Free days, day basis and tier tables per carrier, type and charge kind |
| `charge_periods` | Computed clocks: window, days, amount, status |
| `disputes` | Contestations, waivers and decisions |
| `invoices`, `invoice_lines` | Billing documents and their lines |
| `payments`, `payment_allocations` | Money received and how it was applied |
| `audit_log` | One row per mutation: actor, action, entity, JSON detail |

`report metrics` prints counters to stdout in the Prometheus text exposition format; it
opens no socket and writes nothing.

Nothing else is written: no caches, no temporary files next to the ledger, and
no configuration inside the repository. Backups are explicit zip archives the
operator names.

## What leaves the machine

Nothing, unless an operator turns crash reporting on. Demurly makes no network
calls of its own, has no telemetry, no update check and no licence server.

It reads four environment variables and no others: `DEMURLY_DB` for the ledger
path, `DEMURLY_LOG_LEVEL` for the log level, and `DEMURLY_SENTRY_DSN` /
`DEMURLY_ENVIRONMENT` for crash reporting.

**Crash reporting is off by default.** When `DEMURLY_SENTRY_DSN` is set and the
`sentry` extra is installed, an unexpected crash sends the exception type, the
message, the traceback and the command path to that collector. Ledger paths and
money amounts are scrubbed first, and `send_default_pii` is off, so customer
names, amounts and file paths do not travel. A refusal (`DEMU-…`) is an answer,
not a crash, and is never reported. Unset the variable and nothing leaves at all.

## Personal data

A ledger holds business data: company names, billing email addresses, container
numbers, vessel names and money. It does not ask for personal addresses, phone
numbers or payment card data; payment records hold a method, an amount and a
free-text reference only.

An operator who puts personal data into `customer.name`, `note` fields or the
payment reference is storing it in the ledger and in every backup of it. Treat
the ledger and its backups with the same care as the invoices they replace.

## Retention

The tool keeps everything by default. Deleting a ledger or a backup is the
operator's decision; nothing in the tool deletes history on a schedule, and
voided invoices and cancelled disputes remain in place with their audit rows.

## Import files

`import moves` reads a UTF-8 CSV. Rows are validated exactly like recorded
moves; a rejected row is reported with its line number and refusal code and is
not stored. Unknown columns are refused outright (`DEMU-1018`) so a renamed
column cannot be silently ignored.
