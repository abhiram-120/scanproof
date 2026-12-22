"""Fast tests: values and business rules. No OCR."""
from decimal import Decimal

import pytest

from scanproof import checks
from scanproof.parse import clean, parse_date, parse_money, parse_vat

GOOD = dict(company_name="Meccanica Solari S.r.l.", document_number="FT-1", issue_date="2026-03-01", due_date="2026-04-01", purchase_order="PO-9", tax_id="IT17974054292",
            currency="EUR", subtotal="900.00", tax_amount="198.00", total_amount="1098.00")
codes = lambda v, others=(): [p["code"] for p in checks.run(v, others)]


@pytest.mark.parametrize("s,want", [("1.234,56", "1234.56"), ("1,234.56", "1234.56"), ("12 744,67 €", "12744.67"), ("£9,279.20", "9279.20"), ("900,00", "900.00"), ("-15,00", "-15.00")])
def test_money(s, want):
    assert parse_money(s) == Decimal(want)


@pytest.mark.parametrize("s", ["1234", "12,3", "1.234.567", "abc", "", "1.2345,00"])
def test_money_refuses_to_guess(s):
    assert parse_money(s) is None


@pytest.mark.parametrize("s,want", [("06/08/2026", "2026-08-06"), ("6.8.2026", "2026-08-06"), ("2026-08-06", "2026-08-06"), ("06 Aug 2026", "2026-08-06"), ("6 août 2026", "2026-08-06"), ("31/02/2026", None), ("aes", None)])
def test_dates_are_day_first(s, want):
    assert parse_date(s) == want


def test_vat_fixes_only_what_can_be_proved():
    assert parse_vat("DEO21034581") == "DE021034581"      # O can't appear in a German number
    assert parse_vat("1717974054292") == "IT17974054292"  # IT printed badly, check digit proves it
    assert parse_vat("1717974054293") is None             # same shape, check digit fails: not accepted


def test_company_suffix():
    assert clean("company_name", "Meccanica Solari S.r.l") == "Meccanica Solari S.r.l."


def test_good_invoice_has_no_problems():
    assert codes(GOOD) == []


@pytest.mark.parametrize("change,code", [
    ({"total_amount": "1198.00"}, "total"), ({"total_amount": "1098.01"}, "total"), ({"purchase_order": None}, "missing"), ({"tax_id": "IT17974054293"}, "vat"), ({"tax_id": None}, "no_vat"),
    ({"due_date": "2026-02-01"}, "dates"), ({"tax_amount": "150.00", "total_amount": "1050.00"}, "rate")])
def test_each_problem_is_caught(change, code):
    assert codes({**GOOD, **change}) == [code]


def test_duplicate_needs_same_supplier_and_number():
    other = lambda **k: [dict(name="x", values={**GOOD, **k})]
    assert codes(GOOD, other()) == ["duplicate"]
    assert codes(GOOD, other(document_number="FT-2")) == []
    assert codes(GOOD, other(tax_id="DE953331232", company_name="Other GmbH")) == []
