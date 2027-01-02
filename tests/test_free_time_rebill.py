"""The steps printed after a free-time change, typed exactly as they are printed."""

from __future__ import annotations

import shlex
from typing import Any

import pytest
from tests.test_month_end_answers import BOX, OTHER, Desk, desk

__all__ = ["desk"]

# 2 to 14 November is 12 days, 7 after the five free ones: 5 x 15.00 + 2 x 30.00 = 135.00,
# and 162.00 with 20% tax. Three more free days leave 4 x 15.00 = 60.00, and 72.00 with tax.


def billed(desk: Desk, *boxes: str) -> str:
    desk.on("2026-11-20")
    for box in boxes:
        desk.move(box, "discharge", "2026-11-02")
        desk.move(box, "gate_out", "2026-11-14")
    desk.price()
    bill = desk.do(
        *[
            "invoice",
            "create",
            "--customer",
            "ACME",
            "--issued",
            "2026-11-20",
            "--actor",
            "billing",
        ],
    )
    desk.on("2026-12-10")
    return str(bill["number"])


def grant(desk: Desk, days: int = 3) -> list[dict[str, Any]]:
    words = f"booking free-days --code B1 --kind demurrage --days {days} --reason goodwill"
    priced: list[dict[str, Any]] = desk.do(*words.split(), "--actor", "supervisor")["priced_before"]
    return priced


def follow(desk: Desk, steps: list[str]) -> dict[str, Any]:
    """Type every step, with the number of the new bill where the step asks for it."""
    raised: dict[str, Any] = {}
    for step in steps:
        answer = desk.do(*shlex.split(step.replace("NEW_INVOICE", str(raised.get("number")))))
        if step.startswith("invoice create"):
            raised = answer
    return raised


def every(desk: Desk) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = desk.do("invoice", "list")
    return rows


def pay(desk: Desk, number: str, amount: str) -> None:
    desk.do(
        *f"payment record --customer ACME --received 2026-11-25 --amount {amount}".split(),
        *f"--method bank_transfer --reference R-{amount} --invoice {number} --actor cash".split(),
    )


def test_an_unpaid_bill_is_raised_again_on_the_new_free_time(desk: Desk) -> None:
    number = billed(desk, BOX)
    clocks = grant(desk)
    steps = clocks[0]["steps"]
    assert [step.split(" --")[0] for step in steps] == [
        "invoice void",
        "clock reprice",
        "invoice create",
    ]
    again = follow(desk, steps)
    assert (again["subtotal"], again["total"]) == ("60.00", "72.00")
    assert desk.do("invoice", "show", "--number", number)["invoice"]["status"] == "void"


def test_the_steps_are_printed_as_commands(desk: Desk) -> None:
    number = billed(desk, BOX)
    words = "booking free-days --code B1 --kind demurrage --days 3 --reason goodwill --actor lead"
    code, shown = desk.text(*words.split())
    assert code == 0
    assert f"Invoice {number} bills clock #1 on the old free time. Run in this order:" in shown
    typed = [line.strip() for line in shown.splitlines() if line.startswith("  ")]
    assert follow(desk, typed)["total"] == "72.00"


@pytest.mark.parametrize(
    ("amounts", "applied", "left", "owed"),
    [
        (("162.00",), 1, 90, "0.00"),
        (("100.00", "62.00"), 1, 90, "0.00"),
        (("50.00", "112.00"), 2, 90, "0.00"),
        (("50.00",), 1, 0, "22.00"),
    ],
)
def test_a_paid_bill_keeps_the_rest_as_credit(
    desk: Desk, amounts: tuple[str, ...], applied: int, left: int, owed: str
) -> None:
    number = billed(desk, BOX)
    for amount in amounts:
        pay(desk, number, amount)
    steps = grant(desk)[0]["steps"]
    commands = [" ".join(step.split()[:2]) for step in steps]
    assert commands.count("payment unapply") == len(amounts)
    assert commands.count("payment apply") == applied
    assert "invoice credit" not in commands
    again = follow(desk, steps)
    assert again["total"] == "72.00"
    receipts = [desk.do("payment", "show", "--id", str(n + 1)) for n in range(len(amounts))]
    assert sum(float(receipt["available"]) for receipt in receipts) == left
    ageing = desk.do("report", "ageing", "--as-of", "2026-12-10")
    assert ageing["provision"]["balance"] == owed


def test_one_bill_over_two_boxes_is_voided_once(desk: Desk) -> None:
    billed(desk, BOX, OTHER)
    clocks = grant(desk)
    assert [len(clock["steps"]) for clock in clocks] == [4, 0]
    again = follow(desk, clocks[0]["steps"])
    assert (again["lines"], again["total"]) == (2, "144.00")


def test_a_bill_with_nothing_left_to_charge_is_only_voided(desk: Desk) -> None:
    billed(desk, BOX)
    clocks = grant(desk, days=9)
    steps = clocks[0]["steps"]
    assert [step.split(" --")[0] for step in steps] == ["invoice void", "clock reprice"]
    follow(desk, steps)
    ageing = desk.do("report", "ageing", "--as-of", "2026-12-10")
    assert ageing["provision"]["balance"] == "0.00"


def test_a_credited_bill_gives_the_credit_back_first(desk: Desk) -> None:
    number = billed(desk, BOX)
    desk.do(
        *f"invoice credit --number {number} --issued 2026-11-22 --amount 10.00".split(),
        *["--reason", "goodwill", "--actor", "lead"],
    )
    clocks = grant(desk)
    assert clocks[0]["steps"][0].startswith("invoice reverse-credit")
    assert follow(desk, clocks[0]["steps"])["total"] == "72.00"


@pytest.mark.parametrize(("paid", "first"), [("", "invoice credit"), ("162.00", "payment unapply")])
def test_a_bill_changed_by_a_corrected_move_is_credited(desk: Desk, paid: str, first: str) -> None:
    number = billed(desk, BOX)
    if paid:
        pay(desk, number, paid)
    correct = f"move correct --container {BOX} --booking B1 --kind gate_out --on 2026-11-15"
    desk.do(*correct.split(), "--reason", "slip", "--actor", "lead")
    words = "booking free-days --code B1 --kind demurrage --days 3 --reason goodwill --actor lead"
    _, shown = desk.text(*words.split())
    assert "so it cannot be voided. Run in this order:" in shown
    typed = [line.strip() for line in shown.splitlines() if line.startswith("  ")]
    assert typed[0].startswith(first)
    follow(desk, typed)
    # 2 to 15 November less 8 free days is 5 x 15.00 = 75.00, and 90.00 with tax.
    owed = desk.do("report", "ageing", "--as-of", "2026-12-10")["provision"]["balance"]
    held = desk.do("payment", "show", "--id", "1")["available"] if paid else "0.00"
    assert float(owed) - float(held) == 90.00 - float(paid or 0)


def corrected(desk: Desk, paid: str = "") -> str:
    """One bill whose gate-out moved a day later: 165.00, and 198.00 with tax."""
    number = billed(desk, BOX)
    if paid:
        pay(desk, number, paid)
    correct = f"move correct --container {BOX} --booking B1 --kind gate_out --on 2026-11-15"
    desk.do(*correct.split(), "--reason", "slip", "--actor", "lead")
    return number


def typed(desk: Desk, days: int) -> str:
    """Change the free days, type what is printed, and give back what was printed."""
    words = f"booking free-days --code B1 --kind demurrage --days {days} --reason goodwill"
    _, shown = desk.text(*words.split(), "--actor", "lead")
    follow(desk, [line.strip() for line in shown.splitlines() if line.startswith("  ")])
    return shown


def owes(desk: Desk, paid: str = "") -> float:
    owed = desk.do("report", "ageing", "--as-of", "2026-12-10")["provision"]["balance"]
    held = desk.do("payment", "show", "--id", "1")["available"] if paid else "0.00"
    return float(owed) - float(held)


# 2 to 15 November is 13 days. Less 5, 8, 9 and 6 free ones it is 165.00, 75.00, 60.00 and
# 135.00, and with tax 198.00, 90.00, 72.00 and 162.00.
@pytest.mark.parametrize("paid", ["", "50.00", "162.00"])
@pytest.mark.parametrize(
    ("changes", "total"),
    [
        ((3, 1), 72.00),
        ((3, -3), 198.00),
        ((3, -2), 162.00),
        ((3, 1, -1), 90.00),
        ((3, 1, -4), 198.00),
        ((3, -3, 3), 90.00),
    ],
)
def test_a_second_change_counts_what_was_credited_before(
    desk: Desk, changes: tuple[int, ...], total: float, paid: str
) -> None:
    corrected(desk, paid)
    for days in changes:
        typed(desk, days)
    assert owes(desk, paid) == total - float(paid or 0)


def test_the_second_credit_is_only_the_difference(desk: Desk) -> None:
    corrected(desk)
    assert "--amount 108.00" in typed(desk, 3)
    assert "--amount 18.00" in typed(desk, 1)


def test_unapply_takes_off_what_a_receipt_paid_in_two_goes(desk: Desk) -> None:
    desk.do(
        *[
            "payment",
            "record",
            "--customer",
            "ACME",
            "--received",
            "2026-11-01",
            "--amount",
            "60.00",
        ],
        *["--method", "cash", "--reference", "EARLY", "--allow-credit", "--actor", "cash"],
    )
    number = billed(desk, BOX)
    for amount in ("25.00", "35.00"):
        apply = f"payment apply --id 1 --invoice {number} --amount {amount} --actor cash"
        desk.do(*apply.split())
    off = f"payment unapply --id 1 --invoice {number} --reason slip --actor cash"
    assert desk.do(*off.split())["amount"] == "60.00"
    assert desk.do("payment", "show", "--id", "1")["available"] == "60.00"


def test_a_credit_of_unknown_purpose_leaves_the_amount_to_the_desk(desk: Desk) -> None:
    number = corrected(desk)
    desk.do(
        *f"invoice credit --number {number} --issued 2026-12-10 --amount 12.00".split(),
        *["--reason", "late crane", "--actor", "lead"],
    )
    shown = typed(desk, 3)
    assert "12.00 has been credited on it so far." in shown
    assert "--amount" not in shown


def test_a_corrected_bill_says_when_its_charge_stays(desk: Desk) -> None:
    billed(desk, BOX)
    correct = f"move correct --container {BOX} --booking B1 --kind gate_out --on 2026-11-15"
    desk.do(*correct.split(), "--reason", "slip", "--actor", "lead")
    words = "booking free-days --code B1 --kind demurrage --days -1 --reason slip --actor lead"
    _, shown = desk.text(*words.split())
    assert "so it cannot be voided. Its charge stays as it is." in shown


def test_a_run_names_the_bill_that_takes_another_day(desk: Desk) -> None:
    number = billed(desk, BOX)
    desk.do(*f"invoice void --number {number} --reason slip --actor billing".split())
    words = "invoice run --issued 2026-12-05 --actor billing"
    code, shown = desk.text(*words.split())
    assert code == 0
    raised = next(row for row in every(desk) if row["number"] != number)
    assert raised["issued_on"] == "2026-12-10"
    assert f"{raised['number']} issued 2026-12-10 instead of 2026-12-05: it replaces" in shown
