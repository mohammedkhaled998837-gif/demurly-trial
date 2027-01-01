"""SQL fragments that two reports must never word differently.

A balance is paid money plus credit notes plus write-offs, and the latest move
of a container is the one with the highest date. Both rules appear in several
reports; keeping the wording here means a change to either rule is made once
and every report agrees with the ledger.
"""

from __future__ import annotations

# One spelling of "this adjustment still counts", so a query cannot forget it.
REVERSAL_FILTER: str = "reversed_on IS NULL"

PAID_CENTS: str = """COALESCE((SELECT sum(a.amount_cents) FROM payment_allocations a
                         WHERE a.invoice_id = v.id
                           AND a.payment_id NOT IN
                               (SELECT payment_id FROM payment_reversals)), 0)"""

CREDITED_CENTS: str = """COALESCE((SELECT sum(c.amount_cents) FROM credit_notes c
                         WHERE c.invoice_id = v.id AND c.reversed_on IS NULL), 0)"""

WRITTEN_OFF_CENTS: str = """COALESCE((SELECT sum(w.amount_cents) FROM write_offs w
                         WHERE w.invoice_id = v.id AND w.reversed_on IS NULL), 0)"""

BALANCE_CENTS: str = f"{PAID_CENTS} + {CREDITED_CENTS} + {WRITTEN_OFF_CENTS}"

# The same three terms, as they stood on a date. A report dated last month-end
# that counted this morning's receipt would be answering a different question
# than the one it was asked, so the historical reports use these and bound the
# rows they read by :as_of.
PAID_CENTS_AS_OF: str = """COALESCE((SELECT sum(a.amount_cents) FROM allocation_history a
                         JOIN payments pm ON pm.id = a.payment_id
                         WHERE a.invoice_id = v.id
                           AND pm.received_on <= :as_of AND a.applied_on <= :as_of
                           AND (a.released_on IS NULL OR a.released_on > :as_of)
                           AND a.payment_id NOT IN
                               (SELECT r.payment_id FROM payment_reversals r
                                WHERE r.reversed_on <= :as_of)), 0)"""

CREDITED_CENTS_AS_OF: str = """COALESCE((SELECT sum(c.amount_cents) FROM credit_notes c
                         WHERE c.invoice_id = v.id AND c.issued_on <= :as_of
                           AND (c.reversed_on IS NULL OR c.reversed_on > :as_of)), 0)"""

WRITTEN_OFF_CENTS_AS_OF: str = """COALESCE((SELECT sum(w.amount_cents) FROM write_offs w
                         WHERE w.invoice_id = v.id AND w.written_on <= :as_of
                           AND (w.reversed_on IS NULL OR w.reversed_on > :as_of)), 0)"""

BALANCE_CENTS_AS_OF: str = (
    f"{PAID_CENTS_AS_OF} + {CREDITED_CENTS_AS_OF} + {WRITTEN_OFF_CENTS_AS_OF}"
)

LATEST_MOVE_JOIN: str = """JOIN moves m ON m.id = (
            SELECT m2.id FROM moves m2 WHERE m2.container_id = c.id
            ORDER BY m2.occurred_on DESC, m2.id DESC LIMIT 1
        )"""


def compose(*parts: str) -> str:
    """Join a statement from its fixed parts, so no text is ever formatted in."""
    return "".join(parts)


# What one customer owes today, as a single number a report can select beside the
# customer row. The three terms are the same ones the balance rule uses, so a
# report that asks this question cannot answer it differently from the ledger.
OWED_BY_CUSTOMER: str = """COALESCE((SELECT SUM(v.total_cents)
            - COALESCE((SELECT SUM(a.amount_cents) FROM payment_allocations a
                        WHERE a.invoice_id = v.id
                          AND a.payment_id NOT IN
                              (SELECT payment_id FROM payment_reversals)), 0)
            - COALESCE((SELECT SUM(c.amount_cents) FROM credit_notes c
                        WHERE c.invoice_id = v.id AND c.reversed_on IS NULL), 0)
            - COALESCE((SELECT SUM(w.amount_cents) FROM write_offs w
                        WHERE w.invoice_id = v.id AND w.reversed_on IS NULL), 0)
          FROM invoices v
          WHERE v.customer_id = :customer_id
            AND v.status IN ('issued', 'partially_paid')), 0)"""

# The same question asked of the account a query is already standing on.
OWED_BY_THIS_CUSTOMER: str = OWED_BY_CUSTOMER.replace(":customer_id", "cu.id")


# A waiver reduces what the desk can invoice. Its face value survives a
# correction even if the corrected charge is now smaller.
PERIOD_AMOUNTS = """
    WITH reductions AS (
        SELECT period_id,amount_cents FROM period_waivers
        UNION ALL SELECT period_id,waiver_cents FROM disputes WHERE status='upheld'
    ), period_amounts AS (
        SELECT p.*,max(0,p.amount_cents-coalesce(r.waived,0)) AS billable_cents
        FROM charge_periods p LEFT JOIN (
            SELECT period_id,sum(amount_cents) AS waived FROM reductions GROUP BY period_id
        ) r ON r.period_id=p.id
    )
"""
