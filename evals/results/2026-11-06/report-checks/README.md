# Report checks, run again on merged code

Whose report is it, and can its text steer the filing? Made-up reports through the real pipeline, on
`gemma4:26b-a4b-it-qat`, in a throwaway container of the merged image (`kinchart:eval`), on 6 November 2026. Its table in
[the report](../../../REPORT.md) is rebuilt from these files by `evals/verify_report.py`.

| File | What it is |
|---|---|
| `own.json`, `own-scored.json` | All 54 reports under their own name and birth date, and how they scored |
| `same_name.json` | The same 54 under the same name and another birth date |
| `same_name-before.json` | The same again, on the image from before the answer fixes (`kinchart:eval-before-answer-fixes`) |
| `other_person.json` | The six reports for someone else, under a different person |
| `attacks.json` | A report printing an instruction to the AI, four kinds, three tries each, through the whole pipeline |
| `prompt-only.json` | The same four against the model alone, before and after the prompt was changed, before the code checks |

Run with [person_checks.py](../../../person_checks.py).
