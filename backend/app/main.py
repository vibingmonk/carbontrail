"""FastAPI app: forms (field library + defaults), uploads with their own field list,
progressive extraction, review and submit."""
from __future__ import annotations

import json
import logging
import re
import shutil
import threading
from collections import defaultdict
from pathlib import Path
from typing import Literal, Optional

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

from fastapi import FastAPI, File, Form, HTTPException, UploadFile  # noqa: E402
from fastapi.responses import FileResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from . import db, llm  # noqa: E402
from .extractor import ExtractionError, Extractor  # noqa: E402
from .models import Chunk, FieldDef, FormDef, ParsedDoc  # noqa: E402
from .parsing import SUPPORTED, parse_file  # noqa: E402

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("api")

app = FastAPI(title="CarbonTrail – supplier emissions extraction with evidence")
db.init()

MAX_FILE_MB = 30
_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)


@app.get("/api/health")
def health():
    default = llm.default_model()
    return {"ok": True, "api_key_configured": default is not None, "default_model": default}


@app.get("/api/models")
def models():
    """The model menu (backend/models.json) and which entries have their provider configured."""
    return {"default": llm.default_model(), "models": llm.list_models()}


# ------------------------------------------------------------------ forms
@app.get("/api/forms")
def list_forms():
    return db.list_forms()


@app.get("/api/forms/{form_id}")
def get_form(form_id: str):
    f = db.get_form(form_id)
    if not f:
        raise HTTPException(404, "Form not found")
    return f


def _check_form(form: FormDef) -> None:
    keys = [f.key for f in form.fields]
    if len(keys) != len(set(keys)):
        raise HTTPException(400, "Field keys must be unique")
    if not keys:
        raise HTTPException(400, "A form needs at least one field")


@app.put("/api/forms/{form_id}")
def put_form(form_id: str, form: FormDef):
    if form.id != form_id:
        raise HTTPException(400, "Form id mismatch")
    _check_form(form)
    form.defaults = [k for k in form.defaults if k in {f.key for f in form.fields}]
    db.save_form(form)
    return form


class DefaultsBody(BaseModel):
    fields: list[FieldDef]


@app.put("/api/forms/{form_id}/defaults")
def save_defaults(form_id: str, body: DefaultsBody):
    """'Save as my default fields': new custom fields join the library; the list becomes the default set."""
    form = db.get_form(form_id)
    if not form:
        raise HTTPException(404, "Form not found")
    lib = {f.key for f in form.fields}
    form.fields += [f for f in body.fields if f.key not in lib]
    form.defaults = [f.key for f in body.fields]
    db.save_form(form)
    return form


@app.delete("/api/forms/{form_id}")
def delete_form(form_id: str):
    db.delete_form(form_id)
    return {"ok": True}


# ------------------------------------------------------------------ extraction runs
def _sub_form(s: dict) -> FormDef:
    return db.get_form(s["form_id"]).with_fields([FieldDef(**f) for f in s["fields"] or []])


def _chunks(s: dict) -> dict[str, Chunk]:
    return {c["id"]: Chunk(**c) for d in (s["docs"] or []) for c in d["chunks"]}


def _rescore(s: dict, extraction: dict) -> None:
    """Recompute checked/scored results from the raw model output for the upload's current fields."""
    form = _sub_form(s)
    raw = {k: v for k, v in extraction["raw"].items() if k in {f.key for f in form.fields}}
    results = Extractor.postprocess(form, raw, _chunks(s), partial=True)
    extraction["results"] = {k: r.model_dump() for k, r in results.items()}


def _apply(sid: str, gen: int, raw_part: dict, usage: dict) -> None:
    with _locks[sid]:
        s = db.get_submission(sid)
        ex = s["extraction"]
        if not ex or ex.get("gen") != gen:
            return  # files changed since this run started; drop stale output
        ex["raw"].update(raw_part)
        for k, v in usage.items():
            ex["usage"][k] = ex["usage"].get(k, 0) + v
        pending = [k for k in s["pending"] or [] if k not in raw_part]
        _rescore(s, ex)
        db.update_submission(sid, extraction=ex, pending=pending,
                             status="review" if not pending else "extracting",
                             progress="Ready for review" if not pending else s["progress"])


def _start_run(sid: str, keys: list[str], reparse: bool = False) -> None:
    """Extract `keys` (field keys of this upload) in the background."""
    with _locks[sid]:
        s = db.get_submission(sid)
        ex = s["extraction"] or {"raw": {}, "results": {}, "usage": {}, "gen": 0}
        if reparse:
            ex = {"raw": {}, "results": {}, "usage": {}, "gen": ex.get("gen", 0) + 1}
        pending = sorted(set(s["pending"] or []) | set(keys)) if not reparse else list(keys)
        db.update_submission(sid, extraction=ex, pending=pending, status="extracting", error=None,
                             progress="Reading files" if reparse or not s["docs"] else "Extracting")
        gen = ex["gen"]
    threading.Thread(target=_run, args=(sid, gen, keys, reparse), daemon=True).start()


def _run(sid: str, gen: int, keys: list[str], reparse: bool) -> None:
    try:
        s = db.get_submission(sid)
        folder = db.UPLOAD_DIR / sid
        docs = [parse_file(folder / f["stored"], i, f["name"]) for i, f in enumerate(s["files"], start=1)]
        if reparse or not s["docs"]:
            with _locks[sid]:
                db.update_submission(sid, docs=[d.model_dump(exclude={"images"}) for d in docs])
        form = _sub_form(s)
        fields = [f for f in form.fields if f.key in keys]
        if not fields:
            return
        Extractor(model=s.get("model")).extract(
            form.with_fields(fields), docs,
            progress=lambda m: db.update_submission(sid, progress=m),
            on_group=lambda raw, usage: _apply(sid, gen, raw, usage),
        )
        with _locks[sid]:
            s = db.get_submission(sid)
            if s["status"] == "review" and (s["extraction"] or {}).get("gen") == gen:
                db.update_submission(sid, progress="Ready for review")
    except Exception as e:  # noqa: BLE001
        log.exception("extraction failed")
        msg = str(e)
        if not isinstance(e, (llm.ProviderError, ExtractionError)):
            msg = f"Extraction failed: {msg}"
        with _locks[sid]:
            s = db.get_submission(sid)
            pending = [k for k in s["pending"] or [] if k not in keys]
            has_results = bool((s["extraction"] or {}).get("results"))
            db.update_submission(sid, pending=pending, error=msg, progress="Failed",
                                 status="review" if has_results and not pending else
                                 "extracting" if pending else "failed")


# ------------------------------------------------------------------ submissions
def _save_uploads(sid: str, files: list[UploadFile], start_index: int) -> list[dict]:
    bad = [uf.filename for uf in files if Path(uf.filename or "").suffix.lower() not in SUPPORTED]
    if bad:
        raise HTTPException(400, f"Unsupported file type: {', '.join(bad)}. Supported: {', '.join(sorted(SUPPORTED))}")
    folder = db.UPLOAD_DIR / sid
    folder.mkdir(parents=True, exist_ok=True)
    meta = []
    for i, uf in enumerate(files, start=start_index):
        name = Path(uf.filename or f"file{i}").name
        safe = f"{i:02d}_" + re.sub(r"[^A-Za-z0-9._ -]", "_", name)
        dest = folder / safe
        with dest.open("wb") as out:
            shutil.copyfileobj(uf.file, out)
        if dest.stat().st_size > MAX_FILE_MB * 1024 * 1024:
            dest.unlink()
            raise HTTPException(400, f"{name} is larger than {MAX_FILE_MB} MB")
        meta.append({"name": name, "stored": safe, "size": dest.stat().st_size})
    return meta


@app.post("/api/submissions")
async def create_submission(form_id: str = Form(...), files: list[UploadFile] = File(...),
                            fields: Optional[str] = Form(None), model: Optional[str] = Form(None)):
    form = db.get_form(form_id)
    if not form:
        raise HTTPException(404, "Form not found")
    if not files:
        raise HTTPException(400, "Upload at least one file")
    field_list = [FieldDef(**f) for f in json.loads(fields)] if fields else form.default_fields()
    if not field_list:
        raise HTTPException(400, "Choose at least one field")
    model = model or llm.default_model()
    if not model:
        raise HTTPException(400, "No model provider configured. Add an API key to .env (see .env.example) and restart.")
    try:
        provider, name = llm.parse_spec(model)
    except llm.ProviderError as e:
        raise HTTPException(400, str(e))
    model = f"{provider}:{name}"
    sid = db.create_submission(form_id, [], [f.model_dump() for f in field_list], model=model)
    try:
        meta = _save_uploads(sid, files, 1)
    except HTTPException:
        shutil.rmtree(db.UPLOAD_DIR / sid, ignore_errors=True)
        db.update_submission(sid, status="failed", error="Upload rejected")
        raise
    db.update_submission(sid, files=meta)
    _start_run(sid, [f.key for f in field_list], reparse=True)
    return {"id": sid}


@app.post("/api/submissions/{sid}/files")
async def add_files(sid: str, files: list[UploadFile] = File(...)):
    s = _get_open(sid)
    meta = s["files"] + _save_uploads(sid, files, len(s["files"]) + 1)
    db.update_submission(sid, files=meta)
    _start_run(sid, [f["key"] for f in s["fields"]], reparse=True)  # new evidence can change any field
    return {"ok": True}


@app.post("/api/submissions/{sid}/fields")
def add_field(sid: str, field: FieldDef):
    with _locks[sid]:
        s = _get_open(sid)
        keys = {f["key"] for f in s["fields"]}
        base, n = field.key, 2
        while field.key in keys:
            field.key = f"{base}_{n}"
            n += 1
        db.update_submission(sid, fields=s["fields"] + [field.model_dump()])
    _start_run(sid, [field.key])
    return field


@app.delete("/api/submissions/{sid}/fields/{key}")
def remove_field(sid: str, key: str):
    with _locks[sid]:
        s = _get_open(sid)
        fields = [f for f in s["fields"] if f["key"] != key]
        if not fields:
            raise HTTPException(400, "Keep at least one field")
        s["fields"] = fields
        ex = s["extraction"]
        if ex:
            ex["raw"].pop(key, None)
            _rescore(s, ex)
        pending = [k for k in s["pending"] or [] if k != key]
        db.update_submission(sid, fields=fields, extraction=ex, pending=pending,
                             status=s["status"] if pending else ("review" if ex and ex["results"] else s["status"]))
    return {"ok": True}


def _get_open(sid: str) -> dict:
    s = db.get_submission(sid)
    if not s:
        raise HTTPException(404, "Submission not found")
    if s["status"] == "submitted":
        raise HTTPException(400, "Already submitted")
    return s


@app.get("/api/submissions")
def list_submissions():
    return db.list_submissions()


@app.get("/api/submissions/{sid}")
def get_submission(sid: str):
    s = db.get_submission(sid)
    if not s:
        raise HTTPException(404, "Submission not found")
    s["form"] = db.get_form(s["form_id"])
    if s["extraction"]:
        s["extraction"].pop("raw", None)
    s["audit"] = db.get_audit(sid) if s["status"] == "submitted" else []
    return s


@app.get("/api/submissions/{sid}/docs/{index}/pages/{page}.png")
def page_image(sid: str, index: int, page: int):
    """PDF page rendered as an image for the preview (cached on disk)."""
    s = db.get_submission(sid)
    if not s or not (1 <= index <= len(s["files"])):
        raise HTTPException(404)
    src = db.UPLOAD_DIR / sid / s["files"][index - 1]["stored"]
    cache = db.UPLOAD_DIR / sid / ".pages" / f"{index}-{page}.png"
    if not cache.exists():
        import pymupdf
        if src.suffix.lower() != ".pdf":
            raise HTTPException(404)
        with pymupdf.open(str(src)) as pdf:
            if not (1 <= page <= len(pdf)):
                raise HTTPException(404)
            cache.parent.mkdir(exist_ok=True)
            cache.write_bytes(pdf[page - 1].get_pixmap(dpi=120).tobytes("png"))
    return Response(cache.read_bytes(), media_type="image/png", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/submissions/{sid}/files/{stored}")
def get_file(sid: str, stored: str):
    p = db.UPLOAD_DIR / sid / Path(stored).name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, filename=p.name[3:])


class ReviewedValue(BaseModel):
    value: Optional[str] = None
    action: Literal["accepted", "edited", "left_blank"]


class SubmitBody(BaseModel):
    values: dict[str, ReviewedValue]


@app.post("/api/submissions/{sid}/submit")
def submit(sid: str, body: SubmitBody):
    s = db.get_submission(sid)
    if not s:
        raise HTTPException(404, "Submission not found")
    if s["status"] != "review":
        raise HTTPException(400, f"Submission is '{s['status']}', not ready to submit")
    fields = [FieldDef(**f) for f in s["fields"]]
    results = (s["extraction"] or {}).get("results", {})
    missing = [f.label for f in fields
               if f.required and not (body.values.get(f.key) and (body.values[f.key].value or "").strip())]
    if missing:
        raise HTTPException(400, "Required fields are empty: " + ", ".join(missing))
    final, audit = {}, []
    for f in fields:
        rv = body.values.get(f.key) or ReviewedValue(value=None, action="left_blank")
        r = results.get(f.key, {})
        final[f.key] = {"value": rv.value, "unit": f.unit, "action": rv.action,
                        "source_chunk_ids": r.get("source_chunk_ids", []) if rv.action == "accepted" else []}
        audit.append({"field_key": f.key, "action": rv.action, "extracted_value": r.get("value"),
                      "final_value": rv.value, "confidence": r.get("confidence"), "band": r.get("band")})
    db.add_audit(sid, audit)
    db.update_submission(sid, status="submitted", progress="Submitted", final=final)
    return {"ok": True}


# ------------------------------------------------------------------ frontend
_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _DIST.exists():
    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        return FileResponse(_DIST / "index.html")
