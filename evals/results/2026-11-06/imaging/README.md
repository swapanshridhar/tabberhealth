# Scans and X-rays, 2026-11-06

Everything here is made up. Run on this branch with `gemma4:26b-a4b-it-qat` on a Mac, not on the household's
server, with `evals/imaging_reports.py`.

Each report was read from a PDF and from a scanned copy of it. `own` is the set the code was written against.
Sets 1 and 2 were written by agents who hadn't seen the code, in layouts of their own. `first-pass` is how each
of those did the first time, and the misses there led to the fixes in the commits on this branch. So the final
scores on sets 1 and 2 are after tuning, and only their first passes are unseen results.

Scanned copies keep OCR's slips, such as "glénoid" and "6mm", which count as wrong where a phrase can't be matched.
They're why a person checks the record against the page before it counts.

`blind-sheet3.md` is the final set of 29 Ask answers, marked blind by two readers. `limits/` holds the existing
limits, harder and new questions after this change, shuffled with the answers from before it.
