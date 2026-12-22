"""Makes the test scans. Every company, address and number here is invented.

    python data/make_invoices.py

Each invoice is drawn as HTML, photographed, then damaged the way an office
scanner does it: tilt, blur, grey paper, noise, JPEG, sometimes a stamp.
dev and dev2 were used to write and tune the rules. dev2 was the first test set:
the reader scored 87.3% on it, the failures were studied, and from then on it no
longer counted as unseen. test was generated after that. Layouts F and G appear
ONLY in test, so its score includes designs the rules never saw.
"""
import json
import random
from datetime import date, timedelta
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).parent
SUPPLIERS = {
    "it": [("Meccanica Solari S.r.l.", "Via dell'Artigianato 14, 36100 Vicenza"), ("Cuscinetti Bardi S.p.A.", "Viale Europa 220, 41126 Modena"),
           ("Oleodinamica Ferri S.r.l.", "Via Emilia Est 81, 43123 Parma"), ("Torneria Pezzoli S.n.c.", "Via Brescia 9, 25030 Rovato")],
    "de": [("Hartmann Werkzeugbau GmbH", "Industriestraße 7, 70565 Stuttgart"), ("Keller Dichtungen GmbH", "Am Hafen 32, 47119 Duisburg"),
           ("Lindner Antriebstechnik AG", "Ringweg 5, 90411 Nürnberg")],
    "fr": [("Fonderie Marchand SARL", "12 rue des Forges, 42000 Saint-Étienne"), ("Visserie Delorme SAS", "4 avenue de Lyon, 69800 Saint-Priest"),
           ("Roulements Garnier SAS", "88 route de Lille, 59290 Wasquehal")],
    "en": [("Northgate Fasteners Ltd", "Unit 6 Canal Road, Leeds LS12 2EH"), ("Penrose Hydraulics Ltd", "21 Foundry Lane, Sheffield S9 3TQ"),
           ("Alder Valve Company Ltd", "3 Dock Street, Hull HU1 3DZ")],
}
BUYERS = [("Officina Demo S.r.l.", "Via Prova 1, 20100 Milano", "IT"), ("Sample Works GmbH", "Musterweg 1, 80331 München", "DE"), ("Example Pumps Ltd", "1 Test Road, Bristol BS1 1AA", "GB")]
ITEMS = {
    "it": ["Tubo idraulico DN12", "Cuscinetto a sfere 6204", "Guarnizione OR 24x3", "Valvola di ritegno 1/2", "Vite M8x40 zincata", "Raccordo rapido inox"],
    "de": ["Hydraulikschlauch DN12", "Kugellager 6204", "O-Ring 24x3", "Rückschlagventil 1/2", "Schraube M8x40", "Schnellkupplung Edelstahl"],
    "fr": ["Flexible hydraulique DN12", "Roulement à billes 6204", "Joint torique 24x3", "Clapet anti-retour 1/2", "Vis M8x40 zinguée", "Raccord rapide inox"],
    "en": ["Hydraulic hose DN12", "Ball bearing 6204", "O-ring 24x3", "Check valve 1/2", "Zinc bolt M8x40", "Quick coupling, steel"],
}
L = {  # several wordings per label, because real suppliers never agree on one
    "it": dict(title=["FATTURA", "FATTURA ACCOMPAGNATORIA"], num=["Fattura n.", "Numero fattura", "N. documento"], date=["Data", "Data fattura", "Data documento"], due=["Scadenza", "Data scadenza"], po=["Rif. ordine", "Vs. ordine", "Ordine n."], vat=["P. IVA", "Partita IVA"], to=["Destinatario", "Spett.le", "Cliente"],
               sub=["Imponibile", "Totale imponibile"], tax=["IVA 22%", "Imposta 22%"], tot=["Totale fattura", "Totale documento", "Totale"], cols=["Descrizione", "Qtà", "Prezzo", "Importo"], pay="Pagamento: bonifico bancario"),
    "de": dict(title=["RECHNUNG"], num=["Rechnungsnummer", "Rechnung Nr.", "Beleg-Nr."], date=["Rechnungsdatum", "Datum"], due=["Fällig am", "Zahlbar bis"], po=["Bestellnummer", "Ihre Bestellung"], vat=["USt-IdNr.", "USt-ID"], to=["Rechnung an", "Kunde"],
               sub=["Nettobetrag", "Zwischensumme"], tax=["MwSt. 19%", "USt. 19%"], tot=["Gesamtbetrag", "Rechnungsbetrag"], cols=["Bezeichnung", "Menge", "Preis", "Betrag"], pay="Zahlung per Überweisung"),
    "fr": dict(title=["FACTURE"], num=["Facture n°", "Numéro de facture"], date=["Date", "Date de facture"], due=["Échéance", "Date d'échéance"], po=["Commande n°", "Votre commande"], vat=["N° TVA", "TVA intracom."], to=["Facturé à", "Client"],
               sub=["Total HT", "Montant HT"], tax=["TVA 20%"], tot=["Total TTC", "Net à payer"], cols=["Désignation", "Qté", "Prix", "Montant"], pay="Paiement par virement"),
    "en": dict(title=["INVOICE", "TAX INVOICE"], num=["Invoice no.", "Invoice number", "Document no."], date=["Invoice date", "Date"], due=["Due date", "Payment due"], po=["PO number", "Your order", "PO reference"], vat=["VAT no.", "VAT number"], to=["Bill to", "Invoice to"],
               sub=["Subtotal", "Net total"], tax=["VAT 20%"], tot=["Total due", "Invoice total", "Total"], cols=["Description", "Qty", "Price", "Amount"], pay="Payment by bank transfer"),
}
RATE = {"it": 22, "de": 19, "fr": 20, "en": 20}


def it_vat(rng, valid=True):
    d = [rng.randint(0, 9) for _ in range(10)]
    s = sum(d[0::2]) + sum((x * 2 - 9 if x * 2 > 9 else x * 2) for x in d[1::2])
    c = (10 - s % 10) % 10
    return "IT" + "".join(map(str, d)) + str(c if valid else (c + 3) % 10)


def vat_id(rng, lang, valid=True):
    digits = lambda n: "".join(str(rng.randint(0, 9)) for _ in range(n))
    return {"it": it_vat(rng, valid), "de": "DE" + digits(9), "fr": "FR" + digits(11), "en": "GB" + digits(9)}[lang]


def money(c, lang):
    s = f"{c/100:,.2f}"
    if lang == "en":
        return s
    s = s.replace(",", "X").replace(".", ",").replace("X", ".")
    return s.replace(".", " ") if lang == "fr" else s


def fdate(d, lang):
    return d.strftime({"it": "%d/%m/%Y", "de": "%d.%m.%Y", "fr": "%d/%m/%Y", "en": "%d %b %Y"}[lang])


def build(rng, layout, lang, trap):
    w = {k: (rng.choice(v) if isinstance(v, list) and k != "cols" else v) for k, v in L[lang].items()}
    name, addr = rng.choice(SUPPLIERS[lang])
    buyer = rng.choice(BUYERS)
    d = date(2026, 1, 5) + timedelta(days=rng.randint(0, 330))
    due = d + timedelta(days=rng.choice([30, 45, 60]))
    items = []
    for t in rng.sample(ITEMS[lang], rng.randint(2, 5)):
        q, p = rng.randint(1, 60), rng.randint(150, 18500)
        items.append((t, q, p, q * p))
    sub = sum(i[3] for i in items)
    tax = round(sub * RATE[lang] / 100)
    tot = sub + tax + (rng.choice([900, -2700, 10000]) if trap == "bad_total" else 0)
    num = rng.choice(["FT-2026-{:04d}", "2026/{:04d}", "INV-{:05d}", "R{:06d}"]).format(rng.randint(11, 9899))
    po = None if trap == "missing_po" else rng.choice(["PO-2026-{:04d}", "ODA-{:05d}", "45{:06d}"]).format(rng.randint(101, 9899))
    cur = "GBP" if lang == "en" else "EUR"
    sym = "£" if cur == "GBP" else "€"
    has_due = rng.random() < 0.8
    vat = vat_id(rng, lang, trap != "bad_vat")
    truth = dict(company_name=name, document_number=num, issue_date=d.isoformat(), due_date=due.isoformat() if has_due else None, purchase_order=po,
                 tax_id=vat, currency=cur, subtotal=f"{sub/100:.2f}", tax_amount=f"{tax/100:.2f}", total_amount=f"{tot/100:.2f}")
    m = lambda c: (f"{sym}{money(c, lang)}" if lang == "en" else f"{money(c, lang)} {sym}")
    rows = "".join(f"<tr><td>{t}</td><td class=n>{q}</td><td class=n>{money(p, lang)}</td><td class=n>{money(a, lang)}</td></tr>" for t, q, p, a in items)
    table = f"<table class=items><tr>{''.join(f'<th class={chr(110) if i else chr(116)}>{c}</th>' for i, c in enumerate(w['cols']))}</tr>{rows}</table>"
    meta = [(w["num"], num), (w["date"], fdate(d, lang))] + ([(w["due"], fdate(due, lang))] if has_due else []) + ([(w["po"], po)] if po else [])
    totals = [(w["sub"], m(sub)), (w["tax"], m(tax)), (w["tot"], m(tot))]
    bvat = vat_id(rng, {"IT": "it", "DE": "de", "GB": "en"}[buyer[2]])
    to = f"<div class=to><i>{w['to']}</i><br><b>{buyer[0]}</b><br>{buyer[1]}<br>{w['vat']} {bvat}</div>"
    kv = lambda ps, c="kv": f"<table class={c}>" + "".join(f"<tr><td>{a}</td><td><b>{b}</b></td></tr>" for a, b in ps) + "</table>"
    head = f"<div class=co>{name}</div><div>{addr}</div><div>{w['vat']} {vat}</div>"
    if layout == "A":
        body = f"<div class=row><div>{head}</div><div><h1>{w['title']}</h1>{kv(meta)}</div></div>{to}{table}<div class=right>{kv(totals)}</div><p>{w['pay']}</p>"
    elif layout == "B":
        body = f"<h1>{w['title']}</h1><div class=row><div>{head}</div>{to}</div><div class=grid>" + "".join(f"<div><small>{a}</small><br><b>{b}</b></div>" for a, b in meta) + f"</div>{table}<div class=right>{kv(totals)}</div><p>{w['pay']}</p>"
    elif layout == "C":
        body = f"<div style='text-align:center'>{head}</div><hr>{to}<h1>{w['title']}</h1><div>" + "".join(f"<div>{a}: <b>{b}</b></div>" for a, b in meta) + f"</div>{table}<div class=right>" + "".join(f"<div>{a}: <b>{b}</b></div>" for a, b in totals) + f"</div><p>{w['pay']}</p>"
    elif layout == "D":  # totals in a band with the labels on top, number and date in one strip
        body = f"<div class=row>{to}<div style='text-align:right'>{head}</div></div><h1>{w['title']}</h1><table class=band><tr>" + "".join(f"<th>{a}</th>" for a, _ in meta) + "</tr><tr>" + "".join(f"<td>{b}</td>" for _, b in meta) + f"</tr></table>{table}<table class=band><tr>" + "".join(f"<th>{a}</th>" for a, _ in totals) + "</tr><tr>" + "".join(f"<td>{b}</td>" for _, b in totals) + f"</tr></table><p>{w['pay']}</p>"
    elif layout == "F":  # reversed-out header bar, facts in two columns, totals beside the payment box
        half = (len(meta) + 1) // 2
        body = f"<div class=bar><span>{w['title']}</span><span>{num}</span></div><div class=row><div>{head}</div>{to}</div><div class=row>{kv(meta[:half])}{kv(meta[half:])}</div>{table}<div class=row><p>{w['pay']}</p>{kv(totals, 'kv lead')}</div>"
    elif layout == "G":  # supplier and buyer in one ruled table, labels in capitals, totals continue the item table
        up = lambda s: s.upper()
        body = f"<table class=band><tr><td style='font-weight:400;width:50%'>{head}</td><td style='font-weight:400'>{to}</td></tr></table><div class=row><h1>{w['title']}</h1>{kv([(up(a), b) for a, b in meta])}</div>" + table.replace("</table>", "".join(f"<tr><td></td><td></td><td>{up(a)}</td><td class=n><b>{b}</b></td></tr>" for a, b in totals) + "</table>") + f"<p>{w['pay']}</p>"
    else:  # E: old ERP print-out, monospace, everything boxed
        body = f"<div class=row><div class=box>{head}</div><div class=box>{to}</div></div><div class=row><h1>{w['title']}</h1><div class=box>{kv(meta)}</div></div>{table}<div class=row><p>{w['pay']}</p><div class=box>{kv(totals)}</div></div>"
    font = {"A": "Liberation Sans", "B": "DejaVu Sans", "C": "Liberation Serif", "D": "Liberation Sans", "E": "Liberation Mono", "F": "DejaVu Sans", "G": "Liberation Serif"}[layout]
    css = f"""*{{box-sizing:border-box}}body{{margin:0;width:1240px;height:1754px;padding:80px 90px;background:#fff;color:#161616;font:24px/1.5 '{font}'}}
    .row{{display:flex;justify-content:space-between;gap:40px;align-items:flex-start}}.co{{font-size:34px;font-weight:700}}h1{{font-size:38px;margin:14px 0}}
    .to{{margin:26px 0}}.items{{width:100%;font-size:21px;border-collapse:collapse;margin:36px 0}}.items th,.items td{{border-bottom:1px solid #777;padding:9px 8px;text-align:left}}.items .n{{text-align:right}}
    .kv td{{padding:3px 0 3px 26px}}.kv td:first-child{{padding-left:0}}.right{{display:flex;flex-direction:column;align-items:flex-end}}.kv td+td{{text-align:right}}
    .grid{{display:flex;gap:54px;border-top:2px solid #333;border-bottom:2px solid #333;padding:14px 0}}small{{font-size:19px;color:#444}}
    .band{{width:100%;border-collapse:collapse;margin:20px 0}}.band th{{font-weight:400;font-size:20px;border:1px solid #555;padding:6px 10px;text-align:left;background:#eee}}.band td{{border:1px solid #555;padding:8px 10px;font-weight:700}}
    .bar{{background:#2b3440;color:#fff;padding:16px 24px;font-size:32px;font-weight:700;display:flex;justify-content:space-between;margin-bottom:26px}}.lead tr:last-child{{font-size:28px}}
    .box{{border:1px solid #333;padding:10px 16px}}"""
    return f"<!doctype html><meta charset=utf-8><style>{css}</style>{body}", truth


def scan(img, rng, level):
    """level 0 = tidy office scanner, 1 = ordinary, 2 = rough photocopy"""
    h, w = img.shape[:2]
    npr = np.random.default_rng(rng.randint(0, 10**9))
    if rng.random() < [0.0, 0.35, 0.6][level]:
        s = np.full_like(img, 255)
        x, y = rng.randint(120, 760), rng.randint(300, 1500)
        cv2.rectangle(s, (x, y), (x + 330, y + 96), (170, 90, 70), 5)
        cv2.putText(s, "RECEIVED", (x + 26, y + 64), cv2.FONT_HERSHEY_DUPLEX, 1.75, (170, 90, 70), 4, cv2.LINE_AA)
        M = cv2.getRotationMatrix2D((x + 165, y + 48), rng.uniform(-14, 14), 1)
        s = cv2.warpAffine(s, M, (w, h), borderValue=(255, 255, 255))
        img = cv2.multiply(img, s, scale=1 / 255)
    a = rng.uniform(-1, 1) * [0.5, 1.8, 3.0][level]
    img = cv2.warpAffine(img, cv2.getRotationMatrix2D((w / 2, h / 2), a, 0.97), (w, h), borderValue=(235, 235, 235), flags=cv2.INTER_CUBIC)
    sc = [1.0, 0.86, 0.70][level]
    img = cv2.resize(img, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
    img = cv2.GaussianBlur(img, (0, 0), [0.4, 0.7, 0.85][level])
    h, w = img.shape[:2]
    shade = np.linspace(1, 1 - [0.03, 0.12, 0.24][level], w, dtype=np.float32)[None, :, None]
    if rng.random() < 0.5:
        shade = shade[:, ::-1]
    f = img.astype(np.float32) * shade * np.float32([0.95, 0.97, 0.98]) + [2, 7, 12][level]
    f += npr.normal(0, [2, 6, 11][level], (h, w, 1)).astype(np.float32)
    return cv2.imencode(".jpg", np.clip(f, 0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, [85, 60, 38][level]])[1].tobytes()


def plan(split):
    rng = random.Random({"dev": 11, "dev2": 2026, "test": 90210}[split])
    n, layouts = {"dev": (24, "ABC"), "dev2": (60, "ABCDE"), "test": (60, "ABCDEFG")}[split]
    traps = ["ok"] * 5 + ["bad_total", "missing_po", "bad_vat"]
    for i in range(n):
        lang = ["it", "de", "fr", "en"][(i // len(layouts)) % 4]
        trap = traps[i % len(traps)]
        yield i, rng, layouts[i % len(layouts)], ("it" if trap == "bad_vat" else lang), trap, rng.choice([0, 1, 1, 2])


def main():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"]) if Path("/usr/bin/google-chrome").exists() else p.chromium.launch()
        page = b.new_page(viewport={"width": 1240, "height": 1754})
        for split in ("dev", "dev2", "test"):
            out = HERE / split
            out.mkdir(exist_ok=True)
            truth = []
            for i, rng, layout, lang, trap, level in plan(split):
                html, t = build(rng, layout, lang, trap)
                page.set_content(html)
                img = cv2.imdecode(np.frombuffer(page.screenshot(), np.uint8), cv2.IMREAD_COLOR)
                fn = f"{split}_{i:02d}.jpg"
                (out / fn).write_bytes(scan(img, rng, level))
                truth.append(dict(file=fn, layout=layout, lang=lang, trap=trap, scan_quality=["tidy", "ordinary", "rough"][level], fields=t))
            (out / "truth.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False))
            print(split, len(truth))
        b.close()


if __name__ == "__main__":
    main()
