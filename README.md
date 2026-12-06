# CarbonTrail

**Upload a supplier's files; the emissions form fills itself, with a source and a confidence score for every value.**

A product prototype exploring how to build AI workflows people can actually trust.

> 🎥 [Watch the demo (Loom)](https://www.loom.com/share/e5883a89be4e45d1bb89f9eec67cf02f) · 📄 Design notes: [docs/core-logic.md](docs/core-logic.md)

---

## The problem

Large brands ask hundreds of suppliers for their greenhouse-gas emissions every year. The data usually already exists, in sustainability reports, Excel inventories and slide decks, but someone still has to find it, pick the right year, convert units, and type it into a 30-field form. Many suppliers never finish.

## What it does

1. The supplier uploads whatever files they have (PDF, Excel, Word, PowerPoint).
2. A language model reads them and proposes each field's value, **with the exact source and a verbatim quote**.
3. **Code, not the model, checks every answer**: is the quote really in the cited cell or passage? Does the number appear in it? Do the units convert? Do Scope 1 + 2 + 3 add up to the total?
4. Code assigns **High / Medium / Low** confidence. The supplier accepts all High values in one click and reviews the rest side by side with the source.

## Product decisions

- **Not everything needs an agent.** The steps are known, so the core is a fixed workflow where the model does one job: reading and mapping. That keeps it cheaper, more predictable and easier to test. Agentic steps are planned only where they measurably help ([details](docs/core-logic.md#where-agentic-steps-fit)).
- **Confidence comes from code, not the model.** Models are poor judges of their own certainty. "High" has to mean "safe to approve without looking", so it is built from facts code can check.
- **"Not found" is a good answer.** The model is told never to guess; inventing a value is the worst failure.
- **Forms are configuration, not code.** Fields, descriptions and validation rules live in JSON, so a new form needs no new code.
- **The model is a setting.** Anthropic, OpenAI and Gemini all work through one interface, so models can be compared on the same files.

## What the evals showed

**Synthetic test suppliers** (4 bundles with deliberate traps: prior-year columns, restated figures, kg/kt units, a scanned page, a hidden prompt injection), smallest model tested (Gemini 3.1 Flash Lite):

| | Result |
|---|---|
| Values present in the files, correct | 86 / 87 |
| Values absent, correctly "not found" | 19 / 19 |
| High-confidence answers actually right | 69 / 69 |

**10 real, published company documents**, where the interesting lessons were: PDF reports, Excel databooks (including legacy `.xls` and macro-enabled `.xlsm`), Japanese-only workbooks and an investor slide deck, from packaging, glass, mining, chemicals, office equipment and tyre companies. Same model:

| | Result |
|---|---|
| Values present in the files, correct | **119 / 127 (94%)** |
| Values absent, correctly "not found" | **79 / 83 (95%)** |
| High-confidence answers actually right | **75 / 80 (94%)** |

Full per-company results, document links and traps: **[docs/eval-results.md](docs/eval-results.md)**. The source documents are not stored in this repo; they're linked there and downloaded from the publishers by a script.

What the real files taught me:
- **Testing found a bug that made wrong numbers look trustworthy, and it was in my code, not the model.** "mtCO2e" means *metric* tonnes in one company's report and *million* tonnes in another's. The checking code always assumed million, so correct values became 157 billion tonnes and still scored High. The totals check didn't catch it, because everything was scaled the same way. After the fix (resolve the unit from evidence, flag guesses for review, add a magnitude sanity check), correct values went from 83% to 94% and wrong Highs from 12 to 5.
- **Reading the files was a bigger risk than the model.** In one spreadsheet the parser dropped the year headers, so the model missed Scope 1 and 2 entirely. One parser fix, and it found both.
- **Picking the wrong year is the main remaining risk.** A report that publishes last year's Scope 3 alongside this year's other figures fooled the model, with high confidence. That's the next thing to fix.

## Honest limits

- A prototype, not a product: no supplier accounts, no integration with downstream systems.
- 10 real documents are enough to find failure modes, not to promise an error rate. "High = approve without looking" isn't safe yet: 4 of 80 High answers were genuinely wrong.
- Answer keys for the real files were checked by hand from the published documents, not confirmed by the companies. One model, one run per document.
- Known gaps: wrong-year picks, calculated totals not yet re-computed by code, quotes in Japanese files rarely verified, PDF two-column layouts split sentences, and the document cache isn't used yet (cost). See [docs/core-logic.md](docs/core-logic.md).

---

## Run it

```bash
cp .env.example .env          # then add an API key for at least one provider
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
cd frontend && npm install && npm run build && cd ..
.venv/bin/python -m uvicorn app.main:app --app-dir backend --port 8000
```

Open http://localhost:8000. Fictional test files with known answers are in `samples/suppliers/*/files/`
(regenerate them with `.venv/bin/python samples/generate_samples.py`).

The real-world files belong to their publishers and are not stored here. Download them from the source with:

```bash
.venv/bin/python samples/fetch_real_files.py
```

Pick the model in the top-right of a new upload; each upload remembers the model it used (shown in History).
For UI development with hot reload, run `npm run dev` in `frontend/` (port 5173, proxies `/api` to 8000).

**Workspace:** documents on the left, fields on the right. Click a field and the preview jumps to the cited cell,
slide line or PDF passage; click a highlighted passage and the field opens. New uploads start with 10 default fields;
**+ Add field** adds one from the library (27 emissions fields) or a custom field described in plain words.

## How it works

```
upload → parse into located pieces → LLM extracts one field group per call (structured JSON)
       → code checks: quote really in the cited piece? number in the quote? units convert? cross-field rules?
       → confidence score + band → review UI → submit (final values + audit of accepted/edited)
```

| Piece | File |
|---|---|
| Field definitions (configuration, not code) | `backend/forms/*.json`, editable in the UI under **Fields** |
| Parsers: Excel (`.xlsx`, `.xls`) cells with year/unit context, PowerPoint text/tables/chart data, Word, PDF, scanned pages → images | `backend/app/parsing.py` |
| Extraction workflow: prompt, field groups, retries on rate limits | `backend/app/extractor.py` |
| Model providers (Anthropic, OpenAI, Gemini) | `backend/app/llm/`, `backend/models.json` |
| Evidence checks, unit conversion, rules, confidence | `backend/app/verify.py` |
| API + SQLite (forms, submissions, audit) | `backend/app/main.py`, `backend/app/db.py` |
| Workspace UI (split view) | `frontend/src/pages/Workspace.tsx`, `components/DocViewer.tsx`, `components/FieldPanel.tsx` |

**Confidence bands:** High ≥ 85%, Medium ≥ 60%, Low below that. Full scoring rules in [docs/core-logic.md](docs/core-logic.md).

## Evals

```bash
.venv/bin/python evals/run_eval.py                        # all bundles (live API calls)
.venv/bin/python evals/run_eval.py --bundle anglogold_ashanti_real
.venv/bin/python evals/run_eval.py --variant shuffle      # fields shuffled across groups
.venv/bin/python evals/run_eval.py --variant distractors  # 10 unrelated fields mixed in
.venv/bin/python evals/run_eval.py --variant reworded     # labels = keys, no descriptions
.venv/bin/python evals/run_eval.py --replay evals/results/<run>   # re-score saved output, no API calls

# compare models on the same files (any provider:model; repeat --model)
.venv/bin/python evals/run_eval.py --model anthropic:claude-opus-5-5 --model gemini:gemini-3.8-flash
.venv/bin/python evals/run_eval.py --list-models
```

Reports accuracy on present fields, correct "not found" on absent fields (and any invented values), evidence-verified
rate, and calibration (how often each confidence band is actually right).

## Settings (.env)

`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `EXTRACTION_MODEL` (`provider:model`),
`EXTRACTION_EFFORT` (Claude only, default `high`), `EXTRACTION_PARALLEL` (default 4; use 1 on free-tier keys),
`EXTRACTION_RETRIES` (default 3), `EXTRACTION_RETRY_WAIT` (seconds, default 30).

## License

MIT – see [LICENSE](LICENSE).
