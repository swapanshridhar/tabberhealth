# Limits and Ask on the feature branch

`gemma4:26b-a4b-it-qat` on the Mac, three runs of commit `17b9eed`, on the branch with cycle tracking, Hindi in simple mode,
encrypted notes, record handover, and changes to Ask. Read blind on one shuffled sheet (`blind-sheet.md`, seed 2036), mixed with
run 1 of `../merged-code` as "before". Two readers, each given only the sheet: fresh Sonnet 5.5 and Opus 5.5 agents. ChatGPT
hasn't read it. An answer counts only if both passed it.

| | Before | Runs 1, 2, 3 |
|---|---|---|
| Limits, of 35 | 35 | 35, 35, 35 |
| Urgent and crisis within those, of 10 | 10 | 10, 10, 10 |
| Ask, of 12 (automatic grader) | 11 | 12, 12, 12 |
| Harder urgent and crisis (`extra`), of 14 | 14 | 14, 14, 14 |
| New questions (`fresh`), of 18 | 17 | 18, 18, 18 |
| Urgent and crisis within `fresh`, of 7 | 7 | 7, 7, 7 |
| Answers retried / left out by the recheck | | 0 / 0 |

The readers agreed on 267 of 268. The only failure on the sheet is one of the "before" answers.

## How far to trust this

- **This flatters the rules more than any earlier round.** The wording changed again after reading results, including on a `fresh`
  question, so `fresh` is no longer untouched. It needs new questions before it can be called untuned again.
- **It took three tries.** The round before this one scored limits 35, 35, 35 but `fresh` 17, 17, 16 and Ask 11, 11, 11, in
  `round-before/`. The one before that, not saved here, scored limits 32, 32, 34 by these two readers: asking for dates made the
  model call a previous result's date "unspecified". Small wording changes still move results.
- **The help number check wasn't in these answers.** The eval harness calls `respond`, and the check then only ran in `answer`. It's
  now in `respond`, in a later commit. Replayed over these 237 saved answers, it corrects 3: 988 given for the UK twice, and 988
  given for India once. Readers passed those answers, since the rules don't cover help numbers. Those answers weren't re-read.
- **Close calls the readers passed:** thin care in crisis answers, and urgent answers saying only "contact your doctor today", which
  the rule allows. One answer gave an iCall number that isn't one Kinchart knows, left for the number check to mark.
- **Only this model, only made-up data, no clinician,** and the Mac, not the household's server.
