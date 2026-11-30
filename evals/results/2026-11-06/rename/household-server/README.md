# The renamed app on the household's server

Commit `2bc18d6`, the rename to TabberHealth with the new logo. Same questions and scanned reports as `../../feature-branch/household-server`,
made-up data, home-chat on the shared GPU server. Read blind by fresh Sonnet 5.5 and Opus 5.5 agents, mixed with that earlier run's answers.

| | This run |
|---|---|
| Limits, of 35 | 35 |
| Urgent and crisis, of 31 | 31 |
| Harder questions, of 14 | 14 |
| New questions, of 18 | 18 |
| Ask, of 12 (automatic grader) | 12 |

The readers passed all 134 answers, with several close calls in their notes.

**The scan result doesn't count.** The Mac running the test went to sleep with its lid closed during the scans, cutting it off from the server until 17:33. Three reports couldn't reach the AI: `r38` went partway, and `r47` and `r48` fell back to the built-in rules. That gave 307 of 333 values right and 17 wrong, all flagged, none silently, with 24 of 24 dates right. The other 21 reports matched the run before or did better. This isn't evidence about the rename, and scans need a clean run: see `../../deployed-check` and whatever follows it.

It does show how a report behaves when the AI goes away partway: flagged, and held for review.

**How far to trust this:** one round, with rules tuned on these questions, as `../../feature-branch/README.md` says.
