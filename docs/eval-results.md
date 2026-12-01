# Eval results: real-world supplier files

CarbonTrail was tested on 10 real, publicly published sustainability documents from companies across packaging, glass, mining, chemicals, office equipment and tyres, in the formats suppliers actually send: PDF reports, Excel databooks (including legacy `.xls` and macro-enabled `.xlsm`), Japanese-language workbooks and an investor slide deck.

**About the source files.** The documents belong to the companies that published them and are **not stored in this repository**. Each is linked below, and `samples/fetch_real_files.py` downloads them from the publisher. What the repo contains for each bundle is an answer key (`samples/suppliers/<bundle>/ground_truth.json`) listing the expected value for every form field, plus notes on what makes the file hard. The answer keys were checked by hand against the published documents; they were not confirmed by the companies.

## Headline

Model: Gemini 3.1 Flash Lite (the smallest model tested), one run per bundle.

| | Result |
|---|---|
| Values present in the files, extracted correctly | **119 / 127 (94%)** |
| Values absent from the files, correctly "not found" | **79 / 83 (95%)** |
| High-confidence answers actually right | **75 / 80 (94%)** |

Of the 5 wrong High answers, one is a naming difference rather than an error (the verifier given in Japanese: "SGSジャパン" for SGS Japan). The other 4 are genuine: 3 wrong-year picks and 1 wrong standard.

## The documents

| Bundle | Company & document | Format | What makes it hard |
|---|---|---|---|
| `trivium_packaging_real` | Trivium Packaging – [2024 Sustainability Report](https://www.triviumpackaging.com/news-media/reports/2024-sustainability-report) + [assurance statement](https://www.triviumpackaging.com/media/4pcouk0p/independent-assurance-statement-reissued-20-03-2026.pdf) | PDF ×2 (106 pages) | An older year's figures above the 2024 ones; Scope 3 restated; two-column layout |
| `anglogold_ashanti_real` | AngloGold Ashanti – [2021 ESG data workbook](https://www.aga-reports.com/21/download/AGA-SR21-workbook.xls) | Legacy `.xls`, 18 sheets | kt / t / PJ units; "direct / indirect" instead of "Scope 1 / 2"; year header row |
| `agc_real` | AGC – [ESG data workbook](https://www.agc.com/sustainability/pdf/AGC_esgdata_public.xlsx) | Excel, bilingual | Unit column says "1,000 t" but values are in tonnes; seven year columns; energy only in TJ |
| `ricoh_real` | Ricoh – [environmental performance data](https://www.ricoh.com/-/media/Ricoh/Sites/com/sustainability/data/xlsx/environmental_data.xlsx) | Excel, bilingual | Fiscal year ending March; two different Scope 3 totals; values in thousands |
| `kokuyo_real` | KOKUYO – [ESG data book](https://www.kokuyo.com/sites/default/files/shared_contents/sustainability/assets/xlsx/2026_esg_data.xlsm) | Macro-enabled `.xlsm`, Japanese only | Entirely in Japanese; "non-fossil" vs renewable electricity; macros never run |
| `fortescue_real` | Fortescue – [FY25 ESG databook](https://content.fortescue.com/fortescue17114-fortescueeb60-productionbbdb-8be5/media/project/fortescueportal/shared/documents/reporting/100-ds-gn-0003-fy25-esg-databook-rev5.xlsx) | Excel | "mtCO2-e" means *million* tonnes; fiscal year ending June |
| `vetropack_real` | Vetropack – [2024 Sustainability Report](https://report.vetropack.com/2024/app/uploads/Vetropack_Sustainability_2024.pdf) | PDF | Scope 3 is a year behind (2024 Scope 3 doesn't exist yet); space as thousands separator |
| `tecnoglass_real` | Tecnoglass – [2024 Sustainability Report](https://www.tecnoglass.com/wp-content/uploads/2025/09/Sustainability-Report-2024-english_compressed.pdf) | PDF | "90.472" means 90,472; a national target that isn't the company's; no Scope 3 |
| `ardagh_metal_packaging_real` | Ardagh Metal Packaging – [2024 Sustainability Report](https://ardaghmetalpackaging.com/uploads/media-centre/AMP_Sustainability_Report_2024.pdf) | PDF | "mtCO2e" means *metric* tonnes (opposite of Fortescue); Scope 3 rows numbered by position, not category |
| `michelin_real` | Michelin – [ESG investor roadshow deck](https://dgaddcosprod.blob.core.windows.net/cxf-corporate/attachments/ezxyrgmnt7sp0xs6t8dxhrz9-sg-bernstein-esg-roadshow-investor-presentation.pdf) | Slide deck as PDF | No absolute emissions at all, so it tests that nothing is invented |

## Per-bundle results

| Bundle | Present correct | Absent → not found | High actually right |
|---|---|---|---|
| Trivium Packaging | 19 / 19 | 4 / 4 | 16 / 16 |
| AngloGold Ashanti | 9 / 9 | 10 / 10 | 7 / 7 |
| AGC | 6 / 12 | 10 / 10 | 3 / 4 |
| Ricoh | 15 / 16 | 6 / 6 | 7 / 7 |
| KOKUYO | 9 / 10 | 12 / 12 | 2 / 2 |
| Fortescue | 13 / 13 | 3 / 3 | 5 / 5 |
| Vetropack | 12 / 12 | 7 / 10 | 9 / 12 |
| Tecnoglass | 12 / 12 | 10 / 10 | 10 / 10 |
| Ardagh Metal Packaging | 20 / 20 | 3 / 3 | 13 / 13 |
| Michelin | 4 / 4 | 14 / 15 | 3 / 4 |
| **Total** | **119 / 127** | **79 / 83** | **75 / 80** |

Synthetic test bundles (fictional suppliers with deliberate traps, in `samples/suppliers/`): 86 / 87 present, 19 / 19 absent, 69 / 69 High right.

## What testing on real files found

**1. A unit bug in our own checking code made wrong numbers look trustworthy.** The code treated "mtCO2e" as *million* tonnes every time. Ardagh Metal Packaging uses it to mean *metric* tonnes, so correct values became 157 billion tonnes, and still scored High. The cross-field sum rules didn't catch it, because every value was scaled by the same factor.

The fix ([`backend/app/verify.py`](../backend/app/verify.py)):
- "mt" units are now resolved from the evidence ("million" in the source, the SI symbol `Mt`, or whether the million reading would be impossible), never assumed.
- A unit that had to be inferred is flagged "please confirm", so it can't come out High.
- A new magnitude sanity check flags any value no single company could report (over 2 billion tCO2e or 5 billion MWh) and caps it at Low.

| | Before the fix | After |
|---|---|---|
| Present correct | 105 / 127 (83%) | 119 / 127 (94%) |
| Wrong answers marked High | 12 | 5 |

The fix was tested by re-scoring the saved model outputs, so the model's answers are identical; only the code's checks changed.

**2. Reading the files was a bigger risk than the model.** On the AngloGold workbook, the parser dropped the year header row, so rows reached the model without years or units, and it missed Scope 1 and 2 entirely. After the parser fix it found both (8/9 → 9/9).

**3. Picking the wrong year is now the main remaining risk.** Vetropack's report gives 2023 Scope 3 figures in its 2024 report; the model reported them as 2024 with high confidence (3 of the 4 genuine wrong Highs). AGC's 2024 column was picked instead of 2025 for several values, though those mostly came out Medium or Low.

**4. Japanese-language files work, but checking quotes doesn't yet.** KOKUYO's values were mostly right, but most quotes couldn't be matched to the source text, so correct answers came out Low. That's safe, but it creates review work.

## Caveats

- One model, one run per bundle. Results can vary between runs.
- Answer keys were checked by hand from the published documents, not confirmed by the companies. A few fields are marked "any answer OK" where the documents are genuinely ambiguous.
- "High actually right" counts only fields where the model gave a value.
- 10 bundles is enough to find failure modes, not to promise an error rate. Before "High = approve without looking" can be promised, the remaining wrong-year cases need fixing and testing on more packs.

## Reproduce

```bash
.venv/bin/python samples/fetch_real_files.py                  # download the published files
.venv/bin/python evals/run_eval.py --model gemini:gemini-3.1-flash-lite
```
