"""Score the reader against the known answers.

    python -m eval.run_eval dev2           # tuning sets: dev and dev2
    python -m eval.run_eval test --write   # held-out set, writes eval/results_<engine>.json
    python -m eval.run_eval test --engine gemini --write

"Slipped through" is the number that matters: a wrong value that was marked sure.
"""
import argparse
import json
import statistics
import time
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

from scanproof import checks, reader
from scanproof.parse import FIELDS

ROOT = Path(__file__).parent.parent / "data"
EXPECT = {"bad_total": "total", "bad_vat": "vat", "missing_po": "missing"}


def one(a):
    split, t, engine = a
    r = reader.read((ROOT / split / t["file"]).read_bytes(), engine)
    got = {f: r["fields"][f]["value"] for f in FIELDS}
    return dict(file=t["file"], got=got, state={f: r["fields"][f]["state"] for f in FIELDS}, why={f: r["fields"][f]["why"] for f in FIELDS},
                problems=[p["code"] for p in checks.run(got)], seconds=r["seconds"], engine=r["engine"], usage=r["usage"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("split", choices=["dev", "dev2", "test"])
    ap.add_argument("--engine", default="rules", choices=["rules", "gemini"])
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    truth = json.loads((ROOT / a.split / "truth.json").read_text())
    jobs = [(a.split, t, a.engine) for t in truth]
    if a.engine == "gemini":
        res = []
        for j in jobs:
            res.append(one(j))
            time.sleep(6)  # stay inside the free-tier limit
        if any(r["engine"] != "gemini" for r in res):
            raise SystemExit("Some pages fell back to the built-in reader, so this would not be a fair AI score. Run it again.")
    else:
        with Pool(2) as p:
            res = p.map(one, jobs, chunksize=1)
    n = ok = slipped = flagged = clean_docs = clean_right = 0
    per, group, errors, traps = defaultdict(Counter), defaultdict(Counter), [], defaultdict(Counter)
    for t, r in zip(truth, res):
        doc_ok = True
        for f in FIELDS:
            want, got, st = t["fields"][f], r["got"][f], r["state"][f]
            good = (want or None) == got
            n += 1
            ok += good
            per[f]["ok"] += good
            per[f]["n"] += 1
            for g in (t["layout"], t["scan_quality"], t["lang"]):
                group[g]["ok"] += good
                group[g]["n"] += 1
            need = st == "check" or (st == "empty" and want is not None)
            flagged += st == "check"
            if not good:
                doc_ok = False
                caught = st == "check" or (got is None and f in checks.REQUIRED) or any(f in p["fields"] for p in checks.run(r["got"]))
                slipped += not caught
                errors.append(dict(file=t["file"], field=f, printed=want, read=got, caught=caught, why=r["why"][f], layout=t["layout"], scan=t["scan_quality"]))
        no_touch = not r["problems"] and "check" not in r["state"].values()
        clean_docs += no_touch
        clean_right += no_touch and doc_ok
        if t["trap"] in EXPECT:
            traps[t["trap"]]["n"] += 1
            traps[t["trap"]]["caught"] += EXPECT[t["trap"]] in r["problems"]
    secs = [r["seconds"] for r in res]
    out = dict(split=a.split, engine=a.engine, invoices=len(truth), fields=n, right=ok, accuracy=round(100 * ok / n, 1), wrong=n - ok, slipped=slipped, asked_person=flagged,
               ready_without_edits=clean_docs, ready_and_fully_right=clean_right, traps={k: dict(v) for k, v in traps.items()},
               by_field={f: dict(per[f]) for f in FIELDS}, by_group={k: dict(v) for k, v in sorted(group.items())},
               seconds_median=round(statistics.median(secs), 1), seconds_max=round(max(secs), 1), errors=errors)
    if a.engine == "gemini":
        out["tokens"] = dict(input=sum(r["usage"]["input_tokens"] for r in res), output=sum(r["usage"]["output_tokens"] for r in res))
    print(json.dumps({k: v for k, v in out.items() if k != "errors"}, indent=1))
    for e in errors:
        print("SLIPPED" if not e["caught"] else "caught ", e["file"], e["layout"], e["scan"], e["field"], "| printed:", e["printed"], "| read:", e["read"])
    if a.write:
        (Path(__file__).parent / f"results_{a.engine}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
