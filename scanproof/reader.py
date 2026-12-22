"""The pipeline: straighten -> read -> read again -> decide what a person must look at.

The one rule that matters: nothing is called "sure" on the word of a single read.
Every value is read twice in different ways. If the two disagree, a person decides.
"""
import re
import time
from decimal import Decimal

import cv2

from . import llm, rules, scan
from .parse import DATES, FIELDS, MONEY, REQUIRED, clean, italian_vat_ok, norm, parse_date, parse_money, parse_vat

MIN_CONF = 55


def kind(f):
    return "money" if f in MONEY else "date" if f in DATES else "name" if f == "company_name" else "code"


def same(f, value, seen):
    """Does the second read say the same thing?"""
    if f in MONEY:
        d = parse_money(seen)
        return d is not None and f"{d:.2f}" == value
    if f in DATES:
        return parse_date(seen) == value
    if f == "tax_id":
        return parse_vat(seen) == value
    if f == "company_name":
        return norm(seen).replace(" ", "") == norm(value).replace(" ", "")
    flat = lambda s: re.sub(r"[^A-Z0-9]", "", s.upper()).replace("O", "0").replace("I", "1")
    return flat(seen) == flat(value)


def locate(f, value, ws):
    """Where on the page is this value printed? None means the page does not back it up."""
    flat = [c for r in rules.rows(ws) for c in [r]]
    for r in flat:
        for n in range(1, 7):
            for i in range(len(r) - n + 1):
                part = r[i:i + n]
                if same(f, value, rules.text(part)) or (n > 1 and f in MONEY and same(f, value, "".join(w.text for w in part))):
                    return part
    return None


def prove(fields):
    """Two facts printed on the page can confirm a value better than a second look at it."""
    amounts = [fields[f] for f in ("subtotal", "tax_amount", "total_amount")]
    if all(a["value"] for a in amounts) and any(a["state"] == "check" for a in amounts):
        sub, tax, tot = (Decimal(a["value"]) for a in amounts)
        if tax > 0 and sub + tax == tot:
            for a in amounts:
                if a["state"] == "check":
                    a.update(state="sure", why="Subtotal, tax and total were read separately and add up exactly.")
    v = fields["tax_id"]
    if v["state"] == "check" and v["value"] and v["value"][:2] == "IT" and len(v["value"]) == 13 and italian_vat_ok(v["value"]):
        v.update(state="sure", why="The check digit in the number confirms it.")


def doubt(fields):
    """Patterns that two reads can both get wrong in the same way."""
    n = fields["document_number"]
    if n["state"] == "sure" and re.fullmatch(r"20\d\d1\d{3,}", n["value"] or ""):
        n.update(state="check", why=f"A slash often reads as a 1. Is it {n['value'][:4]}/{n['value'][5:]}?")
    d, missed = fields["due_date"], any(fields[f]["value"] is None for f in REQUIRED if f != "purchase_order")
    if d["state"] == "empty" and missed:
        d.update(state="check", why="Not found, but other values are missing on this page too. Is a due date printed?")


def read(data: bytes, engine="auto"):
    t0 = time.perf_counter()
    page, gray, angle = scan.straighten(scan.load(data))
    ws = scan.words(gray)
    by_rules = rules.extract(ws)
    labelled = by_rules.pop("_seen")
    model, usage, note = None, None, None
    if engine != "rules" and llm.available():
        try:
            ok, jpg = cv2.imencode(".jpg", page, [cv2.IMWRITE_JPEG_QUALITY, 85])
            model, usage = llm.read(jpg.tobytes())
        except Exception as e:  # a model outage must not stop the queue
            note = f"The AI reader was unavailable ({type(e).__name__}), so the built-in reader was used."
    elif engine == "gemini":
        raise RuntimeError("Set GEMINI_API_KEY to use the AI reader.")

    fields = {}
    for f in FIELDS:
        r = by_rules.get(f)
        rv = clean(f, r["value"]) if r else None
        if model is not None:
            v = model[f]
            spot = locate(f, v, ws) if v and f != "currency" else None
            box = rules.box(spot) if spot else (r["box"] if r and rv == v else None)
            if v is None and rv is None:
                out = dict(value=None, box=None, state="empty", why="Not found on the page.")
            elif v is None:
                out = dict(value=rv, box=r["box"], state="check", why="The AI reader did not see this, but the text reader did.")
            elif box:
                out = dict(value=v, box=box, state="sure", why="The AI reader and the text reader agree.")
            else:
                out = dict(value=v, box=r["box"] if r else None, state="check", why=f"The AI reader says {v}. The text reader could not confirm it" + (f" and saw {rv}." if rv else "."))
        elif rv is None and f in labelled:
            out = dict(value=None, box=labelled[f], state="check", why="The label is printed here, but its value could not be read.")
        elif rv is None:
            out = dict(value=None, box=None, state="empty", why="Not found on the page.")
        elif f == "currency":
            out = dict(value=rv, box=r["box"], state="sure" if r["conf"] >= MIN_CONF else "check", why="Read from the currency sign.")
        else:
            second, agree = "", False
            for second in scan.reread(gray, r["box"], kind(f)):
                if agree := same(f, rv, second):
                    break
            if agree and r["conf"] >= MIN_CONF:
                out = dict(value=rv, box=r["box"], state="sure", why="Read twice, same answer both times.")
            elif agree:
                out = dict(value=rv, box=r["box"], state="check", why="Both reads agree, but the print is faint.")
            else:
                out = dict(value=rv, box=r["box"], state="check", why=f"Two reads disagree. The second one saw “{second[:40] or 'nothing'}”.")
        fields[f] = out
    prove(fields)
    doubt(fields)
    return dict(fields=fields, page=page, text="\n".join(rules.text(r) for r in rules.rows(ws)), engine="gemini" if model is not None else "rules",
                usage=usage, note=note, tilt=round(angle, 1), seconds=round(time.perf_counter() - t0, 2))
