"""VAT: the tax a demurrage invoice carries, and the figure the accountant needs."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain import reporting
from demurly.domain.invoices import create_invoice, invoice_view, preview_invoice
from demurly.domain.money import format_cents, parse_basis_points
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import update_customer_terms
from demurly.domain.statement import statement as customer_statement
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import organisation
from demurly.store.db import Database


def _period(db: Database, world: World) -> dict:
    ship(db, world)
    return compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )


def test_a_customer_without_vat_is_billed_exactly_as_before(db: Database, world: World) -> None:
    _period(db, world)
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    assert invoice.invoice["vat_cents"] == 0
    assert invoice.invoice["total_cents"] == 3000


def test_vat_is_charged_on_the_amount_after_discount(db: Database, world: World) -> None:
    _period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    preview = preview_invoice(db, customer_code=world.customer, issued_on="2026-01-24")
    assert preview.vat_cents == 420
    assert preview.total_cents == 3420


def test_vat_follows_the_discount_not_the_subtotal(db: Database, world: World) -> None:
    _period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, discount_bp=1000, vat_bp=1400)
    preview = preview_invoice(db, customer_code=world.customer, issued_on="2026-01-24")
    assert preview.discount_cents == 300
    assert preview.vat_cents == 378
    assert preview.total_cents == 3078


def test_the_stored_invoice_keeps_its_vat(db: Database, world: World) -> None:
    _period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    view = invoice_view(db, invoice.invoice["number"])
    assert view["invoice"]["vat_cents"] == 420
    assert view["outstanding_cents"] == 3420


def test_the_vat_return_totals_the_invoices_of_the_window(db: Database, world: World) -> None:
    _period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    payload = reporting.vat_return(db, start_on="2026-01-01", end_on="2026-01-31")
    assert payload["total_vat"] == "4.20"
    assert payload["months"][0]["month"] == "2026-01"
    assert payload["months"][0]["vat"] == "4.20"


def test_a_later_void_preserves_the_vat_return(db: Database, world: World) -> None:
    from demurly.domain.invoices import void_invoice

    _period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    void_invoice(db, actor="billing", number=invoice.invoice["number"], reason="raised twice")
    payload = reporting.vat_return(db, start_on="2026-01-01", end_on="2026-01-31")
    assert payload["total_vat"] == "4.20"
    assert [row["number"] for row in payload["invoices"]] == [invoice.invoice["number"]]
    reversal = reporting.vat_return(db, start_on="2027-01-01", end_on="2027-01-01")
    assert reversal["total_vat"] == "-4.20"


def test_the_vat_window_must_run_forwards(db: Database, world: World) -> None:
    with pytest.raises(DemurlyError) as caught:
        reporting.vat_return(db, start_on="2026-02-01", end_on="2026-01-01")
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_a_vat_rate_is_read_as_a_percentage() -> None:
    assert parse_basis_points("14", field="vat") == 1400
    assert parse_basis_points("14.5%", field="vat") == 1450
    assert parse_basis_points("0", field="vat") == 0


@pytest.mark.parametrize("bad", ["", "-1", "fourteen", "14.555"])
def test_an_unusable_vat_rate_is_refused(bad: str) -> None:
    with pytest.raises(DemurlyError):
        parse_basis_points(bad, field="vat")


def test_the_invoice_register_carries_net_and_vat(db: Database, world: World, tmp_path) -> None:
    import csv as csv_module

    from demurly.domain.csv_export import export_invoices

    _period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    path = tmp_path / "invoices.csv"
    export_invoices(db, path=path)
    with path.open(newline="", encoding="utf-8") as handle:
        row = next(iter(csv_module.DictReader(handle)))
    assert row["net"] == "30.00"
    assert row["vat"] == "4.20"
    assert row["total"] == "34.20"
    assert format_cents(3420) == row["total"]


def test_a_credit_note_takes_its_tax_out_of_the_month_it_was_issued(
    db: Database, world: World
) -> None:
    from demurly.domain.invoice_adjustments import credit_invoice

    _period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    credit_invoice(
        db,
        actor="billing",
        number=invoice.invoice["number"],
        issued_on="2026-02-03",
        amount="17.10",
        reason="two days were charged twice",
    )
    payload = reporting.vat_return(db, start_on="2026-01-01", end_on="2026-02-28")
    january, february = payload["months"]
    assert january["vat"] == "4.20"
    assert february["vat"] == "-2.10"
    assert february["credited"] == "17.10"
    assert february["vat_reversed"] == "2.10"
    assert payload["total_vat"] == "2.10"


def test_a_credit_note_outside_the_window_changes_nothing(db: Database, world: World) -> None:
    from demurly.domain.invoice_adjustments import credit_invoice

    _period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    credit_invoice(
        db,
        actor="billing",
        number=invoice.invoice["number"],
        issued_on="2026-03-03",
        amount="17.10",
        reason="goodwill",
    )
    payload = reporting.vat_return(db, start_on="2026-01-01", end_on="2026-01-31")
    assert payload["total_vat"] == "4.20"
    assert payload["credit_note_count"] == 0


def test_a_vat_number_is_stored_the_way_the_tax_office_prints_it(
    db: Database, world: World
) -> None:
    from demurly.domain.registry import register_customer

    record = register_customer(
        db,
        actor="credit",
        code="NILE",
        name="Nile Logistics",
        vat_number=" eg 123 456 789 ",
    )
    assert record["vat_number"] == "EG123456789"


@pytest.mark.parametrize("bad", ["AB", "12-34", "x" * 21])
def test_an_unusable_vat_number_is_refused(db: Database, bad: str) -> None:
    from demurly.domain.registry import register_customer

    with pytest.raises(DemurlyError):
        register_customer(db, actor="credit", code="BAD", name="Bad Co", vat_number=bad)


def test_updating_another_term_keeps_the_vat_rate(db: Database, world: World) -> None:
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    update_customer_terms(db, actor="credit", code=world.customer, payment_terms_days=45)
    stored = organisation.get_customer(db.connection, world.customer)
    assert stored["vat_bp"] == 1400


def test_the_vat_return_names_each_customer_number(db: Database, world: World) -> None:
    _period(db, world)
    update_customer_terms(
        db, actor="credit", code=world.customer, vat_bp=1400, vat_number="EG123456789"
    )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    payload = reporting.vat_return(db, start_on="2026-01-01", end_on="2026-01-31")
    assert payload["invoices"][0]["vat_number"] == "EG123456789"


def test_the_vat_return_exports_as_the_file_an_accountant_files(
    db: Database, world: World, tmp_path
) -> None:
    import csv as csv_module

    from demurly.domain.csv_export_accounting import export_vat

    _period(db, world)
    update_customer_terms(
        db, actor="credit", code=world.customer, vat_bp=1400, vat_number="EG123456789"
    )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    path = tmp_path / "vat-2026-01.csv"
    result = export_vat(db, path=path, start_on="2026-01-01", end_on="2026-01-31")
    assert result["rows"] == 1
    assert result["total_vat"] == "4.20"
    with path.open(newline="", encoding="utf-8") as handle:
        row = next(iter(csv_module.DictReader(handle)))
    assert row["vat_number"] == "EG123456789"
    assert row["net"] == "30.00"
    assert row["vat"] == "4.20"
    assert row["total"] == "34.20"


def test_the_vat_export_refuses_to_replace_a_file(db: Database, world: World, tmp_path) -> None:
    from demurly.domain.csv_export_accounting import export_vat

    _period(db, world)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    path = tmp_path / "vat.csv"
    export_vat(db, path=path, start_on="2026-01-01", end_on="2026-01-31")
    with pytest.raises(DemurlyError) as caught:
        export_vat(db, path=path, start_on="2026-01-01", end_on="2026-01-31")
    assert caught.value.code is ErrorCode.DATABASE_EXISTS


def test_the_invoice_register_names_the_customers_vat_number(
    db: Database, world: World, tmp_path
) -> None:
    import csv as csv_module

    from demurly.domain.csv_export import export_invoices

    _period(db, world)
    update_customer_terms(
        db, actor="credit", code=world.customer, vat_bp=1400, vat_number="EG123456789"
    )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    path = tmp_path / "invoices.csv"
    export_invoices(db, path=path)
    with path.open(newline="", encoding="utf-8") as handle:
        row = next(iter(csv_module.DictReader(handle)))
    assert row["vat_number"] == "EG123456789"
    assert row["net"] == "30.00"
    assert row["vat"] == "4.20"


def test_the_invoice_list_carries_the_tax_beside_the_total(db: Database, world: World) -> None:
    from demurly.store import billing

    _period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    row = billing.list_invoices(db.connection)[0]
    assert row["vat_cents"] == 420
    assert row["total_cents"] == 3420


def test_the_statement_shows_the_tax_inside_each_invoice(db: Database, world: World) -> None:
    _period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    payload = customer_statement(db, customer_code=world.customer, as_of="2026-02-01")
    row = payload["invoices"][0]
    assert row["net"] == "30.00"
    assert row["vat"] == "4.20"
    assert row["total"] == "34.20"


def test_the_month_end_pack_carries_the_output_tax(db: Database, world: World) -> None:
    _period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    pack = reporting.monthly_pack(db, month="2026-01")
    assert pack["vat_output"] == "4.20"
    compared = reporting.monthly_pack(db, month="2026-01", compare=True)
    assert compared["change"]["vat_output_cents"] == 420


def test_the_vat_export_adds_up_to_the_return(db: Database, world: World, tmp_path) -> None:
    import csv as csv_module

    from demurly.domain.csv_export_accounting import export_vat
    from demurly.domain.invoice_adjustments import credit_invoice

    _period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    credit_invoice(
        db,
        actor="billing",
        number=invoice.invoice["number"],
        issued_on="2026-01-30",
        amount="17.10",
        reason="two days were charged twice",
    )
    payload = reporting.vat_return(db, start_on="2026-01-01", end_on="2026-01-31")
    path = tmp_path / "vat.csv"
    result = export_vat(db, path=path, start_on="2026-01-01", end_on="2026-01-31")
    assert result["rows"] == 2
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv_module.DictReader(handle))
    assert [row["kind"] for row in rows] == ["invoice", "credit_note"]
    total = sum(round(float(row["vat"]) * 100) for row in rows)
    assert total == payload["total_vat_cents"] == 210


def test_the_return_can_be_read_per_customer(db: Database, world: World) -> None:
    """An EC sales list is per customer, so the tax has to be split that way."""
    _period(db, world)
    update_customer_terms(
        db, actor="credit", code=world.customer, vat_bp=1400, vat_number="EG123456789"
    )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    payload = reporting.vat_return(db, start_on="2026-01-01", end_on="2026-01-31")
    assert [row["customer"] for row in payload["customers"]] == [world.customer]
    assert payload["customers"][0]["vat"] == "4.20"
    assert payload["customers"][0]["net"] == "30.00"
    assert payload["customers"][0]["vat_number"] == "EG123456789"


def test_a_later_void_preserves_the_customer_split(db: Database, world: World) -> None:
    """The tax remains in the original month until the dated reversal."""
    from demurly.domain.invoices import void_invoice

    _period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    void_invoice(db, actor="billing", number=invoice.invoice["number"], reason="raised twice")
    payload = reporting.vat_return(db, start_on="2026-01-01", end_on="2026-01-31")
    assert [(r["customer"], r["vat"]) for r in payload["customers"]] == [(world.customer, "4.20")]


def test_the_vat_command_takes_the_by_customer_flag(tmp_path, capsys) -> None:
    """The split reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db),
                "report",
                "vat",
                "--from",
                "2026-01-01",
                "--to",
                "2026-01-31",
                "--by-customer",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "total_vat\t0.00" in out
    assert "month\t" not in out


def test_the_vat_can_be_read_per_segment(db: Database, world: World) -> None:
    """The return is one filing; a manager arguing about a trade wants its tax."""
    from demurly.domain.registry import update_customer_terms
    from demurly.domain.vat import vat_return

    _period(db, world)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    payload = vat_return(db, start_on="2026-01-01", end_on="2026-03-31")
    segments = {row["segment"]: row for row in payload["segments"]}
    assert "NVOCC" in segments
    assert segments["NVOCC"]["vat"] == payload["total_vat"]


def test_a_segment_missing_a_vat_number_says_so(db: Database, world: World) -> None:
    """A missing number is a setup problem worth seeing before the filing."""
    from demurly.domain.registry import update_customer_terms
    from demurly.domain.vat import vat_return

    _period(db, world)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    rows = vat_return(db, start_on="2026-01-01", end_on="2026-03-31")["segments"]
    assert rows[0]["without_vat_number"] == 1


def test_an_account_with_no_segment_is_counted_as_unassigned(db: Database, world: World) -> None:
    """The rollup must add up to the return."""
    from demurly.domain.vat import vat_return

    _period(db, world)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    rows = vat_return(db, start_on="2026-01-01", end_on="2026-03-31")["segments"]
    assert [row["segment"] for row in rows] == ["unassigned"]


def test_the_segment_view_runs_from_the_parser(db: Database, world: World, capsys) -> None:
    """`report vat --by-segment` prints the segment column."""
    from demurly.cli.main import main
    from demurly.domain.registry import update_customer_terms

    _period(db, world)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db.path),
                "report",
                "vat",
                "--from",
                "2026-01-01",
                "--to",
                "2026-03-31",
                "--by-segment",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "NVOCC" in out
    assert out.splitlines()[0].startswith("segment")
