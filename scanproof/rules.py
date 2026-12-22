"""Find the ten fields on the page using labels and positions. Works with no API key."""
import re
from difflib import SequenceMatcher

from .parse import VAT_RE, norm, parse_date, parse_money, parse_ref, parse_vat

LABELS = {
    "document_number": ["fattura n", "fattura nr", "fattura numero", "numero fattura", "n fattura", "n documento", "numero documento", "rechnungsnummer", "rechnung nr", "rechnungs nr", "beleg nr", "belegnummer",
                        "facture n", "facture no", "numero de facture", "n de facture", "n facture", "invoice no", "invoice number", "invoice nr", "invoice", "document no", "document number"],
    "issue_date": ["data", "data fattura", "data documento", "data emissione", "rechnungsdatum", "datum", "date", "date de facture", "date facture", "date d emission", "invoice date", "issue date", "document date"],
    "due_date": ["scadenza", "data scadenza", "fallig am", "falligkeit", "zahlbar bis", "echeance", "date d echeance", "date echeance", "due date", "payment due", "due"],
    "purchase_order": ["rif ordine", "vs ordine", "ordine n", "ordine", "numero ordine", "bestellnummer", "bestell nr", "ihre bestellung", "commande n", "commande no", "votre commande", "numero de commande", "bon de commande",
                       "po number", "po no", "your order", "po reference", "order no", "order number", "purchase order"],
    "subtotal": ["imponibile", "totale imponibile", "totale netto", "nettobetrag", "zwischensumme", "summe netto", "total ht", "montant ht", "sous total", "subtotal", "sub total", "net total", "net amount", "total net"],
    "tax_amount": ["iva", "imposta", "totale iva", "mwst", "ust", "umsatzsteuer", "tva", "montant tva", "vat", "vat amount", "tax", "sales tax"],
    "total_amount": ["totale fattura", "totale documento", "totale", "totale da pagare", "gesamtbetrag", "rechnungsbetrag", "gesamtsumme", "endbetrag", "total ttc", "net a payer", "montant total", "total due", "invoice total", "total", "amount due", "grand total", "total amount"],
}
BUYER = ["destinatario", "spett le", "cliente", "rechnung an", "kunde", "facture a", "client", "bill to", "invoice to", "ship to", "customer", "intestatario", "rechnungsempfanger"]
SUFFIX = re.compile(r"(?:^|\s)(s\.?\s?r\.?\s?l\.?s?|s\.?\s?p\.?\s?a\.?|s\.?\s?n\.?\s?c\.?|s\.?\s?a\.?\s?s\.?|gmbh|ag|kg|ohg|ug|sarl|sas|eurl|sa|ltd|limited|plc|llp|inc|llc|b\.?v\.?|e\.k\.)\.?$", re.I)
PARSER = {"document_number": parse_ref, "purchase_order": parse_ref, "issue_date": parse_date, "due_date": parse_date, "subtotal": parse_money, "tax_amount": parse_money, "total_amount": parse_money}


def rows(ws):
    out = []
    for w in sorted(ws, key=lambda w: w.cy):
        for r in reversed(out[-6:]):
            ref = r[-1]
            if abs(ref.cy - w.cy) < 0.45 * max(min(ref.h, w.h), 12) and min(ref.h, w.h) > 0.25 * max(ref.h, w.h):
                r.append(w)
                break
        else:
            out.append([w])
    return [sorted(r, key=lambda w: w.x) for r in out]


def chunks(row):
    """Split a row where the gap is clearly wider than a space."""
    out = [[row[0]]]
    for a, b in zip(row, row[1:]):
        (out.append([b]) if b.x - (a.x + a.w) > 1.1 * max(a.h, b.h, 18) else out[-1].append(b))
    return out


def text(c):
    return " ".join(w.text for w in c)


def box(c):
    x, y = min(w.x for w in c), min(w.y for w in c)
    return [x, y, max(w.x + w.w for w in c) - x, max(w.y + w.h for w in c) - y]


def like(a, b):
    if a == b:
        return 1.0
    if min(len(a), len(b)) < 4:
        return 0.0
    s = SequenceMatcher(None, a, b).ratio()
    return s if s >= 0.84 else 0.0


def strip_rate(s):
    return re.sub(r"\s*\d{1,2}( \d)?\s*%.*$", "", s).strip()


def find_labels(chunk):
    """All fields whose label starts this chunk: (score, field, words used). Longer labels win."""
    best = {}
    for n in range(1, min(4, len(chunk)) + 1):
        t = norm(text(chunk[:n]))
        for f, names in LABELS.items():
            cand = strip_rate(t) if f == "tax_amount" else t
            for name in names:
                s = like(cand, name)
                if s and s * len(name) > best.get(f, (0, 0))[0]:
                    best[f] = (s * len(name), n)
    return sorted(((s, f, n) for f, (s, n) in best.items()), reverse=True)


def pieces(chunk, parser):
    """Longest run of words in the chunk that reads as a whole value."""
    for n in range(min(4, len(chunk)), 0, -1):
        for i in range(len(chunk) - n, -1, -1):
            part = chunk[i:i + n]
            v = parser(text(part)) or (parser("".join(w.text for w in part)) if n > 1 and parser is not parse_ref else None)
            if v is not None:
                return v, part
    return None


def extract(ws):
    """-> {field: {"value","box","conf"}}. Only what is found; nothing is filled in."""
    rs = rows(ws)
    cs = [[c for c in chunks(r)] for r in rs]
    flat = [(ri, c, box(c)) for ri, r in enumerate(cs) for c in r]
    found = {"_seen": {}}

    def put(f, score, v, part):
        if f not in found or score > found[f]["score"]:
            found[f] = dict(score=score, value=str(v), box=box(part), conf=min(w.conf for w in part))

    for ri, c, b in flat:
        labels = find_labels(c)
        if not labels:
            continue
        top = labels[0][0]
        for score, f, n in labels:
            if score < top:
                break
            parser = PARSER[f]
            rest = c[n:]
            hit = pieces(rest, parser) if rest else None
            how = 3
            if not hit:  # next chunk on the same row
                right = [x for x in cs[ri] if x[0].x > c[-1].x]
                if right and not find_labels(right[0]):
                    hit, how = pieces(right[0], parser), 2
            if not hit:  # directly underneath, same column
                under = [(x, xb) for rj, x, xb in flat if rj != ri and 0 < xb[1] - b[1] < 4.2 * max(b[3], 20) and xb[0] < b[0] + b[2] + 40 and xb[0] + xb[2] > b[0] - 40]
                under.sort(key=lambda t: t[1][1])
                if under:
                    near = min(under[:3], key=lambda t: (t[1][1] // 12, abs(t[1][0] - b[0])))
                    hit, how = pieces(near[0], parser), 1
            if not hit:
                found.setdefault("_seen", {}).setdefault(f, b)  # the label is there but its value was not readable
            if hit:
                low = b[1] / 1e5 if f in ("subtotal", "tax_amount", "total_amount") else 0  # totals sit low on the page
                put(f, score + how / 10 + low, hit[0], hit[1])

    # who sent it: a company-type name that is not inside the buyer's block
    buyers = [(b[0], b[1], b[3]) for _, c, b in flat if any(like(norm(text(c[:n])), x) > 0.9 for n in (1, 2) for x in BUYER)]
    in_buyer = lambda b: any(-10 < b[1] - y < 5.5 * max(h, 26) * 1.6 and abs(b[0] - x) < 70 for x, y, h in buyers)
    names = [(b[3], -b[1], c, b) for _, c, b in flat if SUFFIX.search(text(c)) and len(c) > 1 and not in_buyer(b)]
    if names:
        _, _, c, b = max(names, key=lambda t: (t[0] > 1.25 * min(n[0] for n in names), t[1]))
        found["company_name"] = dict(value=text(c), box=b, conf=min(w.conf for w in c), score=1)
        vats = []
        for _, c2, b2 in flat:
            for i in range(len(c2)):
                for n in (1, 2, 3):
                    if (v := parse_vat("".join(w.text for w in c2[i:i + n]))):
                        vats.append((in_buyer(b2), abs(b2[1] - b[1]) + abs(b2[0] - b[0]) * 0.3, v, c2[i:i + n]))
                        break
        if vats:
            buyer_side, _, v, part = min(vats, key=lambda t: t[:2])
            if not buyer_side:
                found["tax_id"] = dict(value=v, box=box(part), conf=min(w.conf for w in part), score=1)
    signs = {}
    for w in ws:
        for s, k in (("€", "EUR"), ("EUR", "EUR"), ("£", "GBP"), ("GBP", "GBP"), ("$", "USD"), ("USD", "USD")):
            if s in w.text:
                signs.setdefault(k, []).append(w)
                break
    if signs:
        k = max(signs, key=lambda k: len(signs[k]))
        w = max(signs[k], key=lambda w: w.conf)
        found["currency"] = dict(value=k, box=box([w]), conf=w.conf if len(signs) == 1 and len(signs[k]) > 1 else 40, score=1)
    return found
