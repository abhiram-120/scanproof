"""Slower tests: real scans through the real app."""
import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from scanproof import llm, reader
from scanproof.main import SAMPLES, app
from scanproof.parse import FIELDS

ROOT = Path(__file__).parent.parent
I = {s["file"][0]: i for i, s in enumerate(SAMPLES)}


@pytest.fixture
def web():
    return TestClient(app)


def read(web, n):
    r = web.post(f"/api/samples/{I[n]}")
    assert r.status_code == 200, r.text
    return r.json()


def test_wrong_total_blocks_approval_until_fixed(web):
    d = read(web, "2")
    assert [p["code"] for p in d["problems"]] == ["total"]
    assert web.post(f"/api/docs/{d['id']}/decide", json={"action": "approve"}).status_code == 409
    fixed = f"{float(d['fields']['subtotal']['value']) + float(d['fields']['tax_amount']['value']):.2f}"
    d = web.post(f"/api/docs/{d['id']}/field", json={"field": "total_amount", "value": fixed}).json()
    assert d["queue"] == "ready"
    assert web.post(f"/api/docs/{d['id']}/decide", json={"action": "approve"}).json()["status"] == "approved"
    assert web.post(f"/api/docs/{d['id']}/field", json={"field": "subtotal", "value": "1.00"}).status_code == 409


def test_resent_invoice_is_caught_and_rejecting_it_frees_the_first(web):
    a, b = read(web, "1"), read(web, "6")
    assert "duplicate" in [p["code"] for p in b["problems"]]
    assert web.post(f"/api/docs/{b['id']}/decide", json={"action": "reject"}).status_code == 422  # reason needed
    web.post(f"/api/docs/{b['id']}/decide", json={"action": "reject", "reason": "Sent twice"})
    a = next(d for d in web.get("/api/state").json()["docs"] if d["id"] == a["id"])
    assert a["problems"] == []


def test_unreadable_print_is_asked_about_not_invented(web):
    d = read(web, "5")
    truth = next(t for t in json.loads((ROOT / "data/dev/truth.json").read_text()) if t["file"] == "dev_22.jpg")["fields"]
    for f in FIELDS:
        v = d["fields"][f]
        assert v["value"] == truth[f] or v["value"] is None or v["state"] == "check", f


def test_visitors_cannot_see_each_other(web):
    d = read(web, "4")
    other = TestClient(app)
    assert other.get("/api/state").json()["docs"] == []
    assert other.get(f"/api/docs/{d['id']}/page").status_code == 404
    assert other.post(f"/api/docs/{d['id']}/decide", json={"action": "approve"}).status_code == 404


@pytest.mark.parametrize("name,data", [("a.pdf", b"%PDF-broken"), ("a.jpg", b"hello"), ("a.png", b"")])
def test_bad_files_get_a_clear_answer(web, name, data):
    r = web.post("/api/upload", files={"file": (name, data)})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


def test_blank_page_reports_everything_missing(web):
    b = io.BytesIO()
    Image.new("RGB", (900, 1200), "white").save(b, "PNG")
    d = web.post("/api/upload", files={"file": ("blank.png", b.getvalue())}).json()
    assert all(f["value"] is None for f in d["fields"].values()) and d["queue"] == "review"


def test_scanned_pdf(web):
    b = io.BytesIO()
    Image.open(ROOT / "data/samples" / SAMPLES[I["1"]]["file"]).save(b, "PDF", resolution=150)
    d = web.post("/api/upload", files={"file": ("scan.pdf", b.getvalue())}).json()
    assert d["fields"]["total_amount"]["value"] == "11534.53"


def test_ai_reader_cannot_confirm_its_own_answer(monkeypatch):
    """The model is stubbed: it gets one amount wrong and invents a due date."""
    t = next(t for t in json.loads((ROOT / "data/dev/truth.json").read_text()) if t["file"] == "dev_18.jpg")["fields"]
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "read", lambda jpg: ({**t, "total_amount": "11584.53", "due_date": "2031-01-01"}, {}))
    f = reader.read((ROOT / "data/dev/dev_18.jpg").read_bytes())["fields"]
    assert f["document_number"]["state"] == "sure"
    assert f["total_amount"]["state"] == "check" and f["due_date"]["state"] == "check"


def test_ai_outage_falls_back(monkeypatch):
    def boom(jpg):
        raise TimeoutError
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "read", boom)
    r = reader.read((ROOT / "data/dev/dev_18.jpg").read_bytes())
    assert r["engine"] == "rules" and "unavailable" in r["note"] and r["fields"]["total_amount"]["value"]
