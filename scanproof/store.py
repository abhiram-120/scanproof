"""SQLite storage. Each visitor gets a private workspace, so strangers trying the demo never see each other's files."""
import json
import os
import sqlite3
import time
import uuid

DB = os.getenv("SCANPROOF_DB", "/tmp/scanproof.db")


def db():
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS docs(id TEXT PRIMARY KEY, ws TEXT, name TEXT, created REAL, status TEXT, fields TEXT, meta TEXT, history TEXT, page BLOB)""")
    c.execute("CREATE INDEX IF NOT EXISTS by_ws ON docs(ws, created)")
    return c


def _out(r):
    return dict(id=r["id"], name=r["name"], status=r["status"], fields=json.loads(r["fields"]), meta=json.loads(r["meta"]), history=json.loads(r["history"]))


def add(ws, name, fields, meta, page, status, history):
    i = uuid.uuid4().hex[:12]
    with db() as c:
        c.execute("DELETE FROM docs WHERE created < ?", (time.time() - 86400,))  # uploads live one day at most
        c.execute("INSERT INTO docs VALUES(?,?,?,?,?,?,?,?,?)", (i, ws, name, time.time(), status, json.dumps(fields), json.dumps(meta), json.dumps(history), page))
    return get(ws, i)


def get(ws, i):
    with db() as c:
        r = c.execute("SELECT * FROM docs WHERE id=? AND ws=?", (i, ws)).fetchone()
    return _out(r) if r else None


def page(ws, i):
    with db() as c:
        r = c.execute("SELECT page FROM docs WHERE id=? AND ws=?", (i, ws)).fetchone()
    return r["page"] if r else None


def all(ws):
    with db() as c:
        return [_out(r) for r in c.execute("SELECT id,name,status,fields,meta,history FROM docs WHERE ws=? ORDER BY created", (ws,))]


def save(ws, d):
    with db() as c:
        c.execute("UPDATE docs SET status=?, fields=?, history=? WHERE id=? AND ws=?", (d["status"], json.dumps(d["fields"]), json.dumps(d["history"]), d["id"], ws))


def clear(ws):
    with db() as c:
        c.execute("DELETE FROM docs WHERE ws=?", (ws,))
