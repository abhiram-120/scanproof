import json
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

import cv2
from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import checks, llm, reader, store
from .parse import FIELDS, REQUIRED, clean

ROOT = Path(__file__).parent.parent
SAMPLES = json.loads((ROOT / "data/samples/samples.json").read_text())
MAX_BYTES, MAX_DOCS = 10 * 1024 * 1024, 40
app = FastAPI(title="ScanProof")
busy = threading.Semaphore(2)  # reading is heavy; the rest wait their turn


@app.middleware("http")
async def workspace(request: Request, call_next):
    ws = request.cookies.get("ws", "")
    new = not re.fullmatch(r"[0-9a-f]{32}", ws)
    request.state.ws = uuid.uuid4().hex if new else ws
    r = await call_next(request)
    if new:
        r.set_cookie("ws", request.state.ws, max_age=86400, httponly=True, samesite="lax")
    return r


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def vals(d):
    return {f: d["fields"][f]["value"] for f in FIELDS}


def view(d, every):
    """Problems are worked out fresh each time, never stored, so an edit can't leave a stale answer behind."""
    others = [dict(name=o["name"], values=vals(o)) for o in every if o["id"] != d["id"] and o["status"] != "rejected"]
    problems = checks.run(vals(d), others)
    to_check = [f for f in FIELDS if d["fields"][f]["state"] == "check"]
    if d["status"] == "open":
        d["queue"] = "review" if problems or to_check else "ready"
    else:
        d["queue"] = d["status"]
    return {**d, "problems": problems, "to_check": to_check}


def find(request, i):
    d = store.get(request.state.ws, i)
    if not d:
        raise HTTPException(404, "This invoice is no longer here. Demo files are deleted after a day.")
    return d


def take(ws, name, data):
    if len(store.all(ws)) >= MAX_DOCS:
        raise HTTPException(429, f"This demo holds {MAX_DOCS} invoices. Press Start over to clear it.")
    try:
        with busy:
            r = reader.read(data)
    except ValueError as e:
        raise HTTPException(422, str(e))
    h, w = r["page"].shape[:2]
    jpg = cv2.imencode(".jpg", r["page"], [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
    meta = dict(width=w, height=h, engine=r["engine"], seconds=r["seconds"], tilt=r["tilt"], note=r["note"], text=r["text"])
    sure = sum(f["state"] == "sure" for f in r["fields"].values())
    d = store.add(ws, name, r["fields"], meta, jpg, "open", [dict(at=now(), what=f"Read in {r['seconds']} s. {sure} of {len(FIELDS)} values confirmed.")])
    return view(d, store.all(ws))


@app.get("/api/state")
def state(request: Request):
    every = store.all(request.state.ws)
    return dict(docs=[view(d, every) for d in every], samples=SAMPLES, names=checks.NAMES, required=REQUIRED, ai=llm.available())


@app.post("/api/samples/{n}")
def sample(n: int, request: Request):
    if not 0 <= n < len(SAMPLES):
        raise HTTPException(404, "No such sample.")
    s = SAMPLES[n]
    return take(request.state.ws, s["name"], (ROOT / "data/samples" / s["file"]).read_bytes())


@app.post("/api/upload")
def upload(request: Request, file: UploadFile = File(...)):
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "This file is over 10 MB. Scan at 300 dpi or less.")
    if not data:
        raise HTTPException(422, "This file is empty.")
    return take(request.state.ws, Path(file.filename or "upload").name[:80], data)


@app.get("/api/docs/{i}/page")
def page(i: str, request: Request):
    p = store.page(request.state.ws, i)
    if p is None:
        raise HTTPException(404)
    return Response(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


class Edit(BaseModel):
    field: str
    value: str | None = Field(None, max_length=120)


@app.post("/api/docs/{i}/field")
def edit(i: str, e: Edit, request: Request):
    d = find(request, i)
    if d["status"] != "open":
        raise HTTPException(409, "This invoice is already decided. Reopen it to change a value.")
    if e.field not in FIELDS:
        raise HTTPException(422, "Unknown field.")
    old, new = d["fields"][e.field]["value"], clean(e.field, e.value)
    if e.value and e.value.strip() and new is None:
        raise HTTPException(422, "Write the date as 31/12/2026." if e.field.endswith("date") else "Write the amount like 1234.56.")
    label = checks.NAMES[e.field]
    d["fields"][e.field].update(value=new, state="person", why="Confirmed by a person." if new == old else "Typed by a person.")
    d["history"].append(dict(at=now(), what=f"{label} confirmed: {new or 'not on the invoice'}." if new == old else f"{label} changed from {old or 'empty'} to {new or 'empty'}."))
    store.save(request.state.ws, d)
    return view(d, store.all(request.state.ws))


class Decision(BaseModel):
    action: str
    reason: str = Field("", max_length=300)


@app.post("/api/docs/{i}/decide")
def decide(i: str, x: Decision, request: Request):
    d = find(request, i)
    v = view(d, store.all(request.state.ws))
    if x.action == "approve":
        if d["status"] != "open":
            raise HTTPException(409, "This invoice is already decided.")
        if v["problems"] or v["to_check"]:  # enforced here, not only by the greyed-out button
            raise HTTPException(409, "Fix the open points first. An invoice with a problem can't be approved.")
        d["status"], what = "approved", "Approved."
    elif x.action == "reject":
        if d["status"] != "open":
            raise HTTPException(409, "This invoice is already decided.")
        if not x.reason.strip():
            raise HTTPException(422, "Write a reason, so the supplier can be told.")
        d["status"], what = "rejected", f"Rejected: {x.reason.strip()}"
    elif x.action == "reopen":
        d["status"], what = "open", "Reopened."
    else:
        raise HTTPException(422, "Unknown action.")
    d["history"].append(dict(at=now(), what=what))
    store.save(request.state.ws, d)
    return view(d, store.all(request.state.ws))


@app.post("/api/clear")
def clear(request: Request):
    store.clear(request.state.ws)
    return dict(ok=True)


@app.get("/api/results")
def results():
    return {p.stem.replace("results_", ""): json.loads(p.read_text()) for p in sorted((ROOT / "eval").glob("results_*.json"))}


@app.get("/")
def home():
    return FileResponse(ROOT / "static/index.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
