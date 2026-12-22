"""Business rules. Plain code, so they give the same answer every time and can be read by an accountant."""
from decimal import Decimal

from .parse import REQUIRED, italian_vat_ok

NAMES = dict(company_name="Company name", document_number="Document number", issue_date="Issue date", due_date="Due date", purchase_order="Purchase order reference",
             tax_id="Tax ID", currency="Currency", subtotal="Subtotal", tax_amount="Tax amount", total_amount="Total amount")
RATES = {"IT": [22, 10, 5, 4, 0], "DE": [19, 7, 0], "FR": [20, 10, Decimal("5.5"), Decimal("2.1"), 0], "GB": [20, 5, 0]}


def run(v, others=()):
    """v = {field: value or None}; others = other records in the workspace. -> list of problems that block approval."""
    out = []
    add = lambda code, fields, msg: out.append(dict(code=code, fields=fields, message=msg))
    for f in REQUIRED:
        if not v.get(f):
            add("missing", [f], "No purchase order on this invoice. Ask the supplier for it, or type it in if you have it." if f == "purchase_order" else f"{NAMES[f]} is missing.")
    if not v.get("tax_id"):
        add("no_vat", ["tax_id"], "No supplier tax ID found. An EU invoice between companies should show one.")
    sub, tax, tot = (Decimal(v[k]) if v.get(k) else None for k in ("subtotal", "tax_amount", "total_amount"))
    cur = v.get("currency") or ""
    if None not in (sub, tax, tot) and sub + tax != tot:
        add("total", ["subtotal", "tax_amount", "total_amount"], f"The sum is wrong: {sub} + {tax} = {sub + tax}, but the total says {tot}. Difference {tot - sub - tax:+} {cur}".strip() + ".")
    vat = v.get("tax_id")
    if None not in (sub, tax) and sub > 0 and vat and vat[:2] in RATES:
        if not any(abs(sub * Decimal(r) / 100 - tax) <= Decimal("0.05") for r in RATES[vat[:2]]):
            add("rate", ["subtotal", "tax_amount"], f"Tax works out at {tax / sub * 100:.1f}%, which is not a normal {vat[:2]} rate. It may mix rates, so look at it.")
    if vat and vat[:2] == "IT" and len(vat) == 13 and vat[2:].isdigit() and not italian_vat_ok(vat):
        add("vat", ["tax_id"], f"{vat} is not a valid Italian VAT number: its last digit does not match the rest.")
    if v.get("issue_date") and v.get("due_date") and v["due_date"] < v["issue_date"]:
        add("dates", ["issue_date", "due_date"], "The due date is before the issue date.")
    key = lambda r: ((r.get("tax_id") or (r.get("company_name") or "").lower()), (r.get("document_number") or "").lower())
    if v.get("document_number") and key(v)[0]:
        for o in others:
            if key(o["values"]) == key(v):
                add("duplicate", ["document_number"], f"Same supplier and number as {o['name']}. Paying both would pay twice.")
                break
    return out
