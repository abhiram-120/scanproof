"""Turn printed text into clean values. No guessing: unreadable means None."""
import re
import unicodedata
from datetime import date
from decimal import Decimal

FIELDS = ["company_name", "document_number", "issue_date", "due_date", "purchase_order", "tax_id", "currency", "subtotal", "tax_amount", "total_amount"]
REQUIRED = ["company_name", "document_number", "issue_date", "purchase_order", "subtotal", "tax_amount", "total_amount"]
MONEY = {"subtotal", "tax_amount", "total_amount"}
DATES = {"issue_date", "due_date"}

MONTHS = {}
for i, names in enumerate(["jan gen januar janvier gennaio january", "feb februar fevrier febbraio february fev", "mar marz mars marzo march mrz", "apr april avril aprile avr",
                           "may mai maggio mag", "jun jui juni juin giugno giu june", "jul juli juillet luglio lug july", "aug august aout agosto ago",
                           "sep sept september septembre settembre set", "oct okt oktober octobre ottobre ott october", "nov november novembre", "dec dez dic dezember decembre dicembre december"], 1):
    for n in names.split():
        MONTHS[n] = i


def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return re.sub(r"[^a-z0-9%]+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip()


def parse_money(s):
    """1.234,56 / 1,234.56 / 1 234,56 -> Decimal. Needs exactly two decimals, so a lost comma is caught."""
    s = re.sub(r"(EUR|GBP|USD|CHF|[€£$])", "", s, flags=re.I).strip()
    m = re.fullmatch(r"(-?\d{1,3}(?:[., '\u00a0]\d{3})*|-?\d+)[.,](\d{2})", s)
    if not m:
        return None
    if len(set(re.findall(r"[.,]", m[1]))) > 1:
        return None
    return Decimal(re.sub(r"[^\d-]", "", m[1]) + "." + m[2])


def parse_date(s):
    """Day first, as in Europe. 2026-03-04 is read as ISO."""
    s = re.sub(r"^\W+|\W+$", "", s)
    try:
        if m := re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s):
            d = date(int(m[1]), int(m[2]), int(m[3]))
        elif m := re.fullmatch(r"(\d{1,2})\s?[-/.]\s?(\d{1,2})\s?[-/.]\s?(\d{4})", s):
            d = date(int(m[3]), int(m[2]), int(m[1]))
        elif (m := re.fullmatch(r"(\d{1,2})\.?\s+([^\W\d]+)\.?,?\s+(\d{4})", s)) and norm(m[2]) in MONTHS:
            d = date(int(m[3]), MONTHS[norm(m[2])], int(m[1]))
        else:
            return None
    except ValueError:
        return None
    return d.isoformat() if 2000 <= d.year <= 2099 else None


VAT_RE = {"IT": r"IT\d{11}", "DE": r"DE\d{9}", "FR": r"FR[0-9A-Z]{2}\d{9}", "GB": r"GB(?:\d{9}|\d{12})", "ES": r"ES[0-9A-Z]\d{7}[0-9A-Z]", "NL": r"NL\d{9}B\d{2}", "AT": r"ATU\d{8}"}


def italian_vat_ok(v):
    """Luhn-style check digit that every Italian VAT number carries."""
    d = [int(c) for c in v[2:]]
    s = sum(d[0:10:2]) + sum(x * 2 - 9 if x * 2 > 9 else x * 2 for x in d[1:10:2])
    return (10 - s % 10) % 10 == d[10]


DIGITS = str.maketrans("OQDILSB", "0001158")


def parse_vat(s):
    s = re.sub(r"[^A-Z0-9]", "", s.upper())
    s = re.sub(r"^\d?(?:0E|OE)(?=[0-9OQDILSB]{9}$)", "DE", s)
    if m := re.search(r"(IT|1T|I7|17|11|TT)([0-9OQDILSB]{11})$", s):
        v = "IT" + m[2].translate(DIGITS)
        # IT printed badly looks like 17 or 11. Only accept that reading if the check digit proves it.
        if m[1] in ("IT", "1T") or italian_vat_ok(v):
            return v
    if m := re.search(r"(DE|GB)([0-9OQDILSB]{9})$", s):  # only digits are possible here, so O can only be 0
        return m[1] + m[2].translate(DIGITS)
    return s if s[:2] in VAT_RE and re.fullmatch(VAT_RE[s[:2]], s) else None


def parse_ref(s):
    s = s.strip(" .,:;|")
    return s if re.fullmatch(r"(?=.*\d)[A-Za-z0-9][A-Za-z0-9/_\-.]{2,24}", s) else None


def clean(field, value):
    """One canonical text form per field, used for storing, comparing and scoring."""
    if value is None or str(value).strip() == "":
        return None
    v = str(value).strip()
    if field in MONEY:
        d = Decimal(v) if re.fullmatch(r"-?\d+(\.\d{1,2})?", v) else parse_money(v)
        return None if d is None else f"{d:.2f}"
    if field in DATES:
        return parse_date(v)
    if field == "tax_id":
        return re.sub(r"[^A-Z0-9]", "", v.upper()) or None
    if field == "currency":
        return {"€": "EUR", "£": "GBP", "$": "USD"}.get(v, v.upper()[:3])
    v = re.sub(r"\s+", " ", v)
    if field == "company_name":  # the last dot of S.r.l. is the first thing a scanner loses
        v = re.sub(r"\b([A-Z])\.\s?([a-z])\.\s?([a-zA-Z])\.?$", r"\1.\2.\3.", v)
    return v
