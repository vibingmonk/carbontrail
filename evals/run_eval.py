"""Evaluate extraction against the sample bundles' known answers.

Measures, across all bundles:
  - accuracy on fields whose value is present in the files
  - correct "not found" on fields that are absent (and hallucinations: a value for an absent field)
  - evidence verified rate (quote found where the model said)
  - calibration: how often each confidence band is actually right
Variants test stability without enumerating field sets:
  --variant shuffle      fields shuffled within and across groups
  --variant distractors  10 unrelated fields mixed into the form
  --variant reworded     labels replaced by their keys, descriptions dropped

Models: any "provider:model", e.g.
  --model anthropic:claude-opus-5-5 --model gemini:gemini-3.8-flash --model openai:gpt-5
Several --model flags run each one on the same bundles and print a side-by-side comparison.

Usage:
  .venv/bin/python evals/run_eval.py                       # baseline, default model, live API calls
  .venv/bin/python evals/run_eval.py --variant shuffle
  .venv/bin/python evals/run_eval.py --model gemini:gemini-3.8-flash --model anthropic:claude-haiku-5-5
  .venv/bin/python evals/run_eval.py --list-models         # what's configured in .env
  .venv/bin/python evals/run_eval.py --replay evals/results/<run>   # re-score saved outputs, no API calls
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from app import llm  # noqa: E402
from app.extractor import Extractor  # noqa: E402
from app.models import FieldDef, FormDef  # noqa: E402
from app.parsing import parse_file  # noqa: E402

BUNDLES = ROOT / "samples" / "suppliers"
FORM_PATH = ROOT / "backend" / "forms" / "supplier_emissions.json"
RESULTS = ROOT / "evals" / "results"

DISTRACTORS = [
    ("ceo_name", "Chief executive officer", "text"), ("employee_count", "Number of employees", "number"),
    ("water_withdrawal_m3", "Water withdrawal (m3)", "number"), ("hq_country", "Headquarters country", "text"),
    ("waste_to_landfill_t", "Waste sent to landfill (t)", "number"), ("iso14001_certified", "ISO 14001 certified?", "boolean"),
    ("annual_revenue", "Annual revenue", "number"), ("biodiversity_policy", "Biodiversity policy summary", "longtext"),
    ("lost_time_injury_rate", "Lost time injury rate", "number"), ("board_esg_committee", "Board ESG committee?", "boolean"),
]


# ------------------------------------------------------------------ variants
def make_form(variant: str, seed: int = 7) -> FormDef:
    form = FormDef.model_validate_json(FORM_PATH.read_text())
    rnd = random.Random(seed)
    if variant == "shuffle":
        fields = list(form.fields)
        rnd.shuffle(fields)
        groups = sorted({f.group for f in fields})
        form.fields = [f.model_copy(update={"group": rnd.choice(groups)}) for f in fields]
    elif variant == "distractors":
        groups = sorted({f.group for f in form.fields})
        extra = [FieldDef(key=k, label=lbl, type=t, unit=None, group=rnd.choice(groups)) for k, lbl, t in DISTRACTORS]
        fields = list(form.fields)
        for e in extra:
            fields.insert(rnd.randrange(len(fields) + 1), e)
        form.fields = fields
    elif variant == "reworded":
        form.fields = [f.model_copy(update={"label": f.key.replace("_", " "), "description": "", "hints": ""})
                       for f in form.fields]
    return form


# ------------------------------------------------------------------ scoring
def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def matches(field: FieldDef, got: str | None, want) -> bool:
    if got in (None, ""):
        return False
    if field.type in ("number", "percent"):
        g, w = _num(got), _num(want)
        return g is not None and w is not None and abs(g - w) <= max(abs(w) * 0.01, 0.01)
    if field.type == "boolean":
        as_bool = lambda v: {"yes": "true", "no": "false"}.get(str(v).strip().lower(), str(v).strip().lower())  # noqa: E731
        return as_bool(got) == as_bool(want)
    if field.type in ("enum", "year", "date"):
        return str(got).strip().lower() == str(want).strip().lower()
    threshold = 55 if field.type == "longtext" else 80
    return fuzz.token_set_ratio(str(got).lower(), str(want).lower()) >= threshold


def score_bundle(form: FormDef, results: dict, truth: dict) -> list[dict]:
    rows = []
    for f in form.fields:
        if f.key not in truth:  # distractor fields: just record
            r = results.get(f.key, {})
            rows.append({"key": f.key, "kind": "distractor", "got": r.get("value"), "band": r.get("band")})
            continue
        spec = truth[f.key]
        spec = spec if isinstance(spec, dict) else {"value": spec}
        want = spec.get("value")
        r = results.get(f.key, {})
        got, band = r.get("value"), r.get("band", "missing")
        row = {"key": f.key, "want": want, "got": got, "band": band, "status": r.get("status"),
               "verified": r.get("evidence_verified", False), "confidence": r.get("confidence", 0)}
        if spec.get("any_ok"):
            row.update(kind="ambiguous", correct=None)
        elif want is None:
            row.update(kind="absent", correct=got in (None, ""))
        else:
            ok = matches(f, got, want)
            if not ok and spec.get("absent_ok") and got in (None, ""):
                ok = True
            row.update(kind="present", correct=ok)
            if spec.get("expect_status"):
                row["status_ok"] = r.get("status") == spec["expect_status"]
        rows.append(row)
    return rows


def summarize(all_rows: list[dict]) -> dict:
    present = [r for r in all_rows if r["kind"] == "present"]
    absent = [r for r in all_rows if r["kind"] == "absent"]
    found_present = [r for r in present if r["got"] not in (None, "")]
    s = {
        "present_fields": len(present),
        "present_accuracy": _pct(sum(r["correct"] for r in present), len(present)),
        "absent_fields": len(absent),
        "absent_correct": _pct(sum(r["correct"] for r in absent), len(absent)),
        "hallucinations": [f'{r["key"]}={r["got"]}' for r in absent if not r["correct"]],
        "evidence_verified": _pct(sum(r["verified"] for r in found_present), len(found_present)),
        "calibration": {},
        "wrong": [f'{r["key"]}: got {r["got"]!r}, want {r["want"]!r} ({r["band"]})' for r in present if not r["correct"]],
    }
    for band in ("high", "medium", "low"):
        rows = [r for r in present + absent if r["band"] == band and r["got"] not in (None, "")]
        s["calibration"][band] = {"n": len(rows), "correct": _pct(sum(bool(r["correct"]) for r in rows), len(rows))}
    return s


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.0f}% ({a}/{b})" if b else "n/a"


# ------------------------------------------------------------------ main
def run_one(bundles: list[Path], variant: str, model: str | None, replay: Path | None) -> dict:
    if replay:
        out_dir = replay
        meta = json.loads((out_dir / "run.json").read_text())
        form = make_form(meta["variant"])
        model = meta.get("model")
    else:
        try:
            ex = Extractor(model=model)
        except Exception as e:  # noqa: BLE001 - e.g. no key for this provider; keep comparing the others
            print(f"\n##### {model}: FAILED: {e}")
            return {"model": model, "variant": variant, "error": str(e)}
        model = ex.model
        form = make_form(variant)
        slug = model.replace(":", "_").replace("/", "_")
        out_dir = RESULTS / f"{time.strftime('%Y%m%d-%H%M%S')}-{variant}-{slug}"
        out_dir.mkdir(parents=True)
        (out_dir / "run.json").write_text(json.dumps({"variant": variant, "model": model}))
        meta = {"variant": variant, "model": model}

    print(f"\n##### {meta['variant']} · {model or 'unknown model'}")
    all_rows, usage, seconds = [], llm.empty_usage(), 0.0
    for b in bundles:
        truth = json.loads((b / "ground_truth.json").read_text())["fields"]
        files = sorted((b / "files").iterdir())
        docs = [parse_file(p, i) for i, p in enumerate(files, start=1)]
        if replay:
            saved = json.loads((out_dir / f"{b.name}.json").read_text())
            chunks = {c.id: c for d in docs for c in d.chunks}
            results = {k: r.model_dump() for k, r in Extractor.postprocess(form, saved["raw"], chunks).items()}
        else:
            print(f"→ {b.name}: extracting from {len(files)} file(s)…", flush=True)
            try:
                saved = ex.extract(form, docs)
            except Exception as e:  # noqa: BLE001 - one model failing shouldn't stop a comparison
                print(f"  FAILED: {e}")
                return {"model": model, "variant": meta["variant"], "error": str(e), "dir": out_dir}
            (out_dir / f"{b.name}.json").write_text(json.dumps(saved, indent=2))
            results = saved["results"]
            for k in usage:
                usage[k] += saved["usage"].get(k, 0)
            seconds += saved["seconds"]
            print(f"  done in {saved['seconds']}s", flush=True)
        rows = score_bundle(form, results, truth)
        for r in rows:
            r["bundle"] = b.name
        all_rows += rows
        bs = summarize(rows)
        print(f"  {b.name}: present {bs['present_accuracy']}, absent→not found {bs['absent_correct']}, "
              f"evidence verified {bs['evidence_verified']}")

    s = summarize(all_rows)
    s["usage"] = usage
    s["seconds"] = round(seconds, 1)
    print(f"\n=== SUMMARY ({meta['variant']} · {model}) ===")
    for k in ("present_accuracy", "absent_correct", "evidence_verified"):
        print(f"{k:20s} {s[k]}")
    print("calibration (value given → actually right):")
    for band, v in s["calibration"].items():
        print(f"  {band:7s} n={v['n']:3d}  correct {v['correct']}")
    if s["hallucinations"]:
        print("hallucinated values for absent fields:", ", ".join(s["hallucinations"]))
    if s["wrong"]:
        print("wrong values:")
        for w in s["wrong"]:
            print("  -", w)
    for r in [r for r in all_rows if "status_ok" in r]:
        print(f"conflict detection {r['bundle']}/{r['key']}: {'ok' if r['status_ok'] else 'missed'} (status={r['status']})")
    if not replay:
        print(f"tokens: {usage}  time: {s['seconds']}s")
    (out_dir / "summary.json").write_text(json.dumps({"model": model, "variant": meta["variant"],
                                                      "summary": s, "rows": all_rows}, indent=2))
    print(f"Saved to {out_dir.relative_to(ROOT)}")
    return {"model": model, "variant": meta["variant"], "summary": s, "dir": out_dir}


def print_comparison(runs: list[dict]) -> None:
    cols = ["model", "present ok", "absent ok", "verified", "high right", "time"]
    table = []
    for r in runs:
        if "error" in r:
            table.append([r["model"], "failed", "", "", "", ""])
            continue
        s = r["summary"]
        table.append([r["model"], s["present_accuracy"], s["absent_correct"], s["evidence_verified"],
                      s["calibration"]["high"]["correct"], f"{s['seconds']}s"])
    widths = [max(len(str(x)) for x in col) for col in zip(cols, *table)]
    line = lambda row: "  ".join(str(x).ljust(w) for x, w in zip(row, widths))  # noqa: E731
    print("\n=== MODEL COMPARISON (" + runs[0]["variant"] + ") ===")
    print(line(cols))
    print(line(["-" * w for w in widths]))
    for row in table:
        print(line(row))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="baseline", choices=["baseline", "shuffle", "distractors", "reworded"])
    ap.add_argument("--model", action="append", help='"provider:model"; repeat to compare models')
    ap.add_argument("--bundle", help="only this bundle (folder name)")
    ap.add_argument("--replay", help="re-score a saved results folder without calling the API")
    ap.add_argument("--list-models", action="store_true", help="show models from backend/models.json and exit")
    args = ap.parse_args()

    if args.list_models:
        for m in llm.list_models():
            print(f"{'✓' if m['available'] else ' '} {m['id']:40s} {m['label']}"
                  + ("" if m["available"] else f"   ({m['missing']})"))
        print(f"\ndefault: {llm.default_model()}")
        return

    bundles = sorted(p for p in BUNDLES.iterdir() if (p / "ground_truth.json").exists())
    if args.bundle:
        bundles = [b for b in bundles if b.name == args.bundle]
    missing = [b for b in bundles if not (b / "files").is_dir() or not any((b / "files").iterdir())]
    for b in missing:
        print(f"Skipping {b.name}: no files. Real-world bundles need: .venv/bin/python samples/fetch_real_files.py")
    bundles = [b for b in bundles if b not in missing]
    if not bundles:
        sys.exit("No sample bundles. Run: .venv/bin/python samples/generate_samples.py")

    if args.replay:
        run_one(bundles, args.variant, None, Path(args.replay).resolve())
        return
    runs = [run_one(bundles, args.variant, m, None) for m in (args.model or [None])]
    if len(runs) > 1:
        print_comparison(runs)


if __name__ == "__main__":
    main()
