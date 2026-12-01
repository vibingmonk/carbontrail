"""SQLite storage: forms (user-configurable field sets), submissions, audit trail."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from .models import FormDef

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "app.db"
UPLOAD_DIR = DATA_DIR / "uploads"
FORMS_DIR = ROOT / "forms"

_lock = threading.Lock()


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    UPLOAD_DIR.mkdir(exist_ok=True)
    with _lock, _conn() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS forms (
                id TEXT PRIMARY KEY, definition TEXT NOT NULL, updated_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS submissions (
                id TEXT PRIMARY KEY, form_id TEXT NOT NULL, status TEXT NOT NULL,
                progress TEXT, files TEXT NOT NULL, docs TEXT, extraction TEXT,
                final TEXT, error TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL,
                fields TEXT, pending TEXT, model TEXT);
            CREATE TABLE IF NOT EXISTS audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT, submission_id TEXT NOT NULL,
                field_key TEXT NOT NULL, action TEXT NOT NULL, extracted_value TEXT,
                final_value TEXT, confidence REAL, band TEXT, at REAL NOT NULL);
            """
        )
        cols = {r["name"] for r in c.execute("PRAGMA table_info(submissions)")}
        for col in ("fields", "pending", "model"):
            if col not in cols:
                c.execute(f"ALTER TABLE submissions ADD COLUMN {col} TEXT")
    # seed bundled form templates (don't overwrite user edits)
    for p in sorted(FORMS_DIR.glob("*.json")):
        form = FormDef.model_validate_json(p.read_text())
        if get_form(form.id) is None:
            save_form(form)


# ------------------------------------------------------------------ forms
def save_form(form: FormDef) -> None:
    with _lock, _conn() as c:
        c.execute("INSERT OR REPLACE INTO forms VALUES (?,?,?)",
                  (form.id, form.model_dump_json(), time.time()))


def get_form(form_id: str) -> Optional[FormDef]:
    with _conn() as c:
        row = c.execute("SELECT definition FROM forms WHERE id=?", (form_id,)).fetchone()
    return FormDef.model_validate_json(row["definition"]) if row else None


def list_forms() -> list[dict]:
    with _conn() as c:
        rows = c.execute("SELECT definition FROM forms ORDER BY updated_at DESC").fetchall()
    out = []
    for r in rows:
        f = FormDef.model_validate_json(r["definition"])
        out.append({"id": f.id, "name": f.name, "description": f.description, "field_count": len(f.fields)})
    return out


def delete_form(form_id: str) -> None:
    with _lock, _conn() as c:
        c.execute("DELETE FROM forms WHERE id=?", (form_id,))


# ------------------------------------------------------------------ submissions
def create_submission(form_id: str, files: list[dict], fields: list[dict] | None = None,
                      model: str | None = None) -> str:
    sid = uuid.uuid4().hex[:12]
    now = time.time()
    with _lock, _conn() as c:
        c.execute("INSERT INTO submissions (id, form_id, status, progress, files, fields, pending, model, created_at, "
                  "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (sid, form_id, "queued", "Queued", json.dumps(files), json.dumps(fields or []), "[]", model, now, now))
    return sid


def update_submission(sid: str, **fields: Any) -> None:
    cols, vals = [], []
    for k, v in fields.items():
        cols.append(f"{k}=?")
        vals.append(json.dumps(v) if isinstance(v, (dict, list)) else v)
    cols.append("updated_at=?")
    vals.append(time.time())
    with _lock, _conn() as c:
        c.execute(f"UPDATE submissions SET {', '.join(cols)} WHERE id=?", (*vals, sid))


def get_submission(sid: str) -> Optional[dict]:
    with _conn() as c:
        row = c.execute("SELECT * FROM submissions WHERE id=?", (sid,)).fetchone()
    if not row:
        return None
    d = dict(row)
    for k in ("files", "docs", "extraction", "final", "fields", "pending"):
        d[k] = json.loads(d[k]) if d[k] else None
    return d


def list_submissions() -> list[dict]:
    with _conn() as c:
        rows = c.execute("SELECT id, form_id, status, files, model, created_at, updated_at FROM submissions "
                         "ORDER BY created_at DESC LIMIT 100").fetchall()
    return [{**dict(r), "files": json.loads(r["files"])} for r in rows]


def add_audit(sid: str, entries: list[dict]) -> None:
    now = time.time()
    with _lock, _conn() as c:
        c.executemany(
            "INSERT INTO audit (submission_id, field_key, action, extracted_value, final_value, confidence, band, at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            [(sid, e["field_key"], e["action"], e.get("extracted_value"), e.get("final_value"),
              e.get("confidence"), e.get("band"), now) for e in entries])


def get_audit(sid: str) -> list[dict]:
    with _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM audit WHERE submission_id=? ORDER BY id", (sid,))]
