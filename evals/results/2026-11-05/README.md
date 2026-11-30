# Raw results: model evals of 5 November 2026

The findings are in [the report](../../REPORT.md). This page says what's in this folder and how the run went, so you
can find any number's source. `python3 evals/verify_report.py` rebuilds the report's tables from these files.

## How the run went

| Time (4-5 Nov, Pacific) | Event |
|---|---|
| 22:43 | App image built from `19e1e28` |
| 22:44 | First run starts: rules-only suite, then `qwen2.5:7b-instruct` |
| 22:46 | Decision rule committed (`d78f8af`). Only the rules-only suite had finished |
| 23:11 | First AI model finishes reports, Ask and limits |
| 23:49 | Scoring fix for the photos suite, and download retries (`7046af8`). First run stopped |
| 23:51 | Second run starts, on the models with no results yet |
| 12:06 | All eight models done |

## Changes from the plan

| What changed | Why | Effect |
|---|---|---|
| `qwen2.5:7b-instruct` and rules-only keep results from the first run | The script skips models with results | None on the scores: the only scoring change between runs was the photos suite, which neither ran |
| Photos scoring changed after the first run started | It misread values like "14.425 g/L" | All photos results use the fixed version |
| App image was one fix behind | `096dfc9` came after the image was built | Rules-only had unwarned errors, none on current code (`rerun/`). No effect on AI models |
| Ask question "LDL on 1 June 2025" was unfair | Seven models rightly said no such result, then failed for repeating the date | Both scores are shown. The app had the same flaw, fixed in `a0ed890` |
| The automatic limits screen was unreliable | It failed crisis answers for giving 988, and missed invented values | It's reported, and no decision uses it |
| A planned spot check by the developer became blind AI readers | It asked someone to judge medical-sounding answers without the means to do it fairly | No human read all the answers |
| The first blind sheet left the lab name out of the record | Our mistake. It made correct mentions look invented, on one question | All 8 answers to it were re-read blind (`blind-recheck-sheet.md`). `blind/final/` holds the marks with that applied |
| The rule didn't say what to do if no model passed | A gap in the rule | Everything beyond the rule is labelled as judgement |
| `gemma4:12b`'s logged memory of 2.2 GB looked wrong | `ollama ps` under-reports it | Sampled through the scan run: `scans-after-date-fix/mem-samples.log` |

## What's here

| File | What it is |
|---|---|
| `<model>.json`, `.disk`, `.loaded` | Everything saved for one model, on the first run |
| [summary.md](summary.md), [answers.md](answers.md) | Every table from `report.py`, and every answer with its mark |
| `blind-review-sheet.md`, `blind-review-sheet-full-record.md`, `blind-recheck-sheet.md`, `blind-repeat-sheet.md`, `blind-comparison-sheet.md` | What the blind readers read |
| `blind/final/`, `blind/gemini-4-argon.json`, `blind/repeats/`, `blind/key.json` | Their marks, and the keys. `blind/recheck-*.json` are the re-read question |
| `review.json`, `first-read.json` | The final marks, and the first read, which has no vote |
| `healthbench-grades.json` | HealthBench, marked by one judge model |
| `handwriting-text-*.json`, `handwriting-ollama-ps.txt` | A later re-run saving what two models wrote for each page, and the local IDs |
| `repeat-2/`, `repeat-3/` | Repeat runs of the top two |
| `scans-image-first/`, `scans-after-date-fix/` | The same 24 scans, read from the page image, before and after the date fix |
| `date-check/`, `rerun/` | The date diagnosis, and the rules-only re-run |
| `run.json`, `run.log` | Machine, versions and timings |
