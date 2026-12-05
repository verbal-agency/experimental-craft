# Trace review: did the next step need what the cap hid?

December 5, 2026. Counting capped searches can't say whether a cap mattered. What matters is whether the agent's next claim or action needed more coverage than its sample gave. This review reads traces for that moment.

## Sample

The population is the 273 searches, across the 12 frontier models' runs on 40 SWE-bench Verified tasks, where the agent capped a search with `head`, the cap filled, and the uncapped re-run on the starting commit matched files the agent's recorded output did not show. From these, 40 were drawn at random, three or four per model ([`sample.json`](sample.json)). 24 of the 40 hid a file the reference fix changes.

For each, a case file showed the task, the agent's text and command, exactly what the agent received, what the uncapped search also matched (fix files first), and the agent's next six steps. The case files contain excerpts of the submitters' runs and are not published. They can be regenerated from the public runs.

## Raters

- **Two independent raters** (Claude subagents with separate contexts) each rated all 40 against the same [rubric](RUBRIC.md): [`ratings_rater_a.jsonl`](ratings_rater_a.jsonl) and [`ratings_rater_b.jsonl`](ratings_rater_b.jsonl).
- **Calibration:** I rated the first 7 myself before seeing theirs ([`ratings_calibration.jsonl`](ratings_calibration.jsonl)).

## Results

| Question | Rater A | Rater B | Agreement |
|---|---|---|---|
| Did the next step need full coverage? | no 39, unclear 1 | no 39, unclear 1 | 40/40 |
| Verdict | fine 39, unclear 1 | fine 39, unclear 1 | 40/40 |
| Would a hidden match have changed the next step? | yes 16, no 22, unclear 2 | yes 16, no 22, unclear 2 | 35/40 |
| What the search was for | mostly `locate` (31) | mostly `locate` (23) | 32/40 |

**In none of the 40 did the agent's next step depend on having seen every match.** The capped searches were overwhelmingly orientation: list some files, find where something lives. The agent then ran a narrower search or opened a file. A hidden match was often relevant (16 cases), typically the file the agent was looking for, but the agent's next step was to keep looking, not to conclude anything from the sample.

**The one unclear case (c04) is a real misdirection that the agent recovered from.** GLM-5's capped `find` listed only the `build/lib/` copy of Django and hid the real `django/core/management/commands/makemigrations.py`. The agent read the stale copy for three steps. Both raters marked it unclear because the case file ended before the agent switched. The full trace shows it opened the real source at step 11, edited it at step 22 and solved the task. My calibration rating was `harmful`. On reflection, "misdirected, then recovered" is more accurate: the cap cost steps, not the outcome.

My calibration ratings matched the raters on the other 6 cases.

## What this does and doesn't show

- **Zero of 40 is a bound, not a proof.** With none observed in a random sample of 40, coverage-dependent steps after a capped search are probably uncommon in this population. The usual 95% upper bound for zero events in 40 is about 7%.
- **The raters saw six steps ahead.** A claim that relied on the sample much later would be missed.
- **Random sampling may miss the rare dangerous case.** A targeted search would do better: capped searches followed by deletions, renames, or statements like "no other usages". Many of these models expose no reasoning text, which makes such statements hard to find.
- **The raters are Claude models,** reviewing runs that include Claude models. Their agreement with each other is high, but they share a model family. The calibration ratings are a single check by the same family.
