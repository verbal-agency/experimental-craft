# Absence claims in real agent trajectories

How often does a coding agent say something isn't in a file after seeing only part of it, and how often is it wrong?

## Data

- [nebius/SWE-agent-trajectories](https://huggingface.co/datasets/nebius/SWE-agent-trajectories) (CC-BY-4.0): 80,036 SWE-agent runs on GitHub issues by fine-tuned Llama 3 models (8B, 70B, 405B), published December 2024. This study used the first of 12 shards: **6,670 runs** (6,018 by the 70B model, 511 by 8B, 141 by 405B).
- [nebius/SWE-bench-extra](https://huggingface.co/datasets/nebius/SWE-bench-extra) for each task's repository and base commit.

The SWE-agent file viewer shows 100 lines at a time and ends each view with "(N more lines below)", so the agent is always told when its view is partial. It also has `search_file` and `search_dir` commands that cover a whole file or directory.

## Method

1. [`mine.py`](mine.py) finds sentences in the agent's replies that claim something is absent from a whole file, for example "`Foo` is not defined in `bar.py`" or "`bar.py` does not contain `Foo`". It skips sentences that limit themselves ("in these lines", "so far", "scroll down").
2. For each claim it records what the agent had done first: which lines of the file it had been shown, whether it had already searched for the name, and whether a line mentioning the name had already appeared.
3. A **gap claim** is one made after a partial view, with no earlier search for the name, no earlier sight of it, and no edit to the file.
4. [`check.py`](check.py) fetches each claimed file at the task's base commit from GitHub and checks whether the name is there. A claim that something is "not defined" is wrong if the file defines it. A claim that something is "not present" or "not used" is wrong if the name appears at all.

```sh
python3 -I trajectories/mine.py train-00000-of-00012.parquet --out claims.jsonl
python3 -I trajectories/check.py claims.jsonl swe-bench-extra.parquet --out checked.jsonl
```

Outputs: [`claims_shard0.jsonl`](claims_shard0.jsonl) (every absence claim) and [`gap_claims_shard0.jsonl`](gap_claims_shard0.jsonl) (gap claims with the check result).

## Results

| | Count |
|---|---:|
| Runs | 6,670 |
| File-level absence claims | 1,716 |
| Made after searching for the name | 1,266 (74%) |
| Made after the name had already been shown | 186 |
| Made after viewing the whole file | 112 |
| Hedged | 36 |
| Made after editing the file | 14 |
| **Gap claims: partial view, no search** | **102** (6% of absence claims), in 37 runs |
| Gap claims checked against the repository | 99 (68 distinct task, file and name) |
| **Wrong** | **7 distinct claims, in 7 runs** |

Every wrong claim concerned a definition past the lines the agent had seen. For example, `imageSize` is defined at line 563 of a 1,115-line file, and the agent had seen 100 lines. `model_schema` is at line 136 of a 983-line file, also after 100 lines. The other 61 distinct gap claims were right, because the name really was not in the file. They were right by luck, not by evidence. One task alone (a search for a `BibTexParser` class that does not exist) produced 36 of the 99 checked claims.

After a wrong claim, 2 agents searched straight away and corrected themselves. 6 of the 7 runs did not resolve their issue, and 4 of those ran out of context. That cannot be attributed to the claim: 83% of runs in the whole dataset do not resolve.

## Are the shards different?

[`shard_meta.py`](shard_meta.py) read the small columns (task, model, outcome, exit status) of all 12 shards over HTTP without downloading the trajectories.

- **Shards are blocks of tasks, not sorted by outcome or model.** Every run of a task sits next to the others (16 runs per task on average, up to 125), and each shard holds about 300 tasks from about 210 repositories. Task order is not alphabetical, and only 11 of 3,591 tasks straddle a shard boundary.
- **Outcome rates differ by shard because the tasks differ.** The resolved rate ranges from 12.6% to 23.1% (16.7% overall). The model mix is similar everywhere: 90–96% 70B, 3–8% 8B, 1–2% 405B.
- **The sampling unit is the task, not the run.** Shard 0's 6,670 runs are only 307 tasks.

[`sample_blocks.py`](sample_blocks.py) then took one random row group (670 to 1,000 runs) from each of the other 11 shards and ran the same miner and check. Results are in [`gap_claims_sample.jsonl`](gap_claims_sample.jsonl).

| | Shard 0 (all) | Sample of shards 1–11 |
|---|---:|---:|
| Runs (tasks) | 6,670 (307) | 10,339 (474) |
| Absence claims | 1,716 | 2,622 |
| Made after a search | 75% | 76% |
| Gap claims per 1,000 runs | 15 | 14 |
| Distinct gap claims checked | 68 | 121 |
| Wrong | 7 (10%) | 21 (17%) |
| Tasks with a wrong claim | 7 (2.3%) | 18 (3.8%) |

Behaviour is stable across the dataset: three quarters of absence claims follow a search, and gap claims come at about 1.5 per 100 runs. The share of gap claims that are wrong varies more, because a single task can dominate a block. Shard 0's 10% is diluted by the task that produced 36 correct claims about a class that does not exist, and in the sample one block had 39 gap claims from 6 runs. Pooled, 28 of 189 distinct gap claims were wrong (15%).

I read all 21 wrong claims in the sample. 18 are clearly wrong, with the definition past the lines the agent saw, for example `transpile` at line 3,844 of a 6,211-line file after 100 lines. 3 are doubtful: "the `validate` module is not available" (the word appears, but not as a module), "the `Field` class is not defined" (it is defined as a function), and "no classes that extend `StyleProcessors`" (the name appears, but no subclass may exist).

## Frontier models: SWE-bench Verified submissions

The SWE-agent data comes from one harness that flags partial views and from 2024 open models. To test current models, I sampled the [SWE-bench experiments](https://github.com/SWE-bench/experiments) submissions: the February 2026 batch of mini-SWE-agent v2.0.0, where 13 models ran on the same harness. I took 40 random tasks from SWE-bench Verified for each model, 520 runs in all ([`frontier_sample.json`](frontier_sample.json)). Trajectories come from the public `swe-bench-submissions` S3 bucket via [`mini_swe.py`](mini_swe.py).

### Why the claim miner does not transfer

mini-SWE-agent gives the model a single `bash` tool, and many models expose little or no prose. On one task, GPT-5.2 and DeepSeek V3.2 runs contained no text at all (reasoning is encrypted or absent), Claude Opus 4.6 had 40 words, and the Gemini 3 models about 10,000. Counting stated absence claims would mostly measure how much reasoning each provider exposes. So this part measures what agents do, from commands and outputs alone.

### Two data problems in the submissions

- **The GPT-5.2 Codex submission contains GPT-5.2 runs.** All 40 sampled trajectories are byte-identical to the GPT-5.2 (high) submission, and every response names `gpt-5.2-2025-12-11`. It is excluded, leaving 12 models.
- **Gemini 3 Pro's per-task results mark all 500 tasks unsolved**, although its metadata reports 69.6% resolved. Its solve count is shown as unavailable.

### Method

[`capped.py`](capped.py) finds searches (grep, rg, find, ls -R) that were cut off:

- **Self-capped:** the agent piped the search into `head` (or used `grep -m`), and the output filled the cap. Nothing tells the agent that more results exist.
- **Harness-cut:** mini-SWE-agent kept the head and tail of a long output, noted how many characters were elided, and added a warning. This happened 387 times in the sample, almost never on a search.

After each cut-off search, the agent **followed up** if one of its next six commands repeated the pattern without the cap, counted matches, or raised the cap. Otherwise it **moved on**.

[`rerun.py`](rerun.py) then re-ran each self-capped search without its cap, on a checkout of the task's base commit. What the agent saw comes from the output recorded in its trajectory: a file counts as hidden if the uncapped re-run matched it and the recorded output did not show it. (An earlier version compared against the first lines of the re-run, which can come back in a different order. That flagged 138 searches, 11 of them wrongly, and missed 15.) It records what the cap hid and whether that included a file the reference fix (the SWE-bench Verified gold patch) changes. Only plain search pipelines are executed: grep, find without `-exec` or `-delete`, `xargs grep`, sort, uniq, wc and similar. 53 of 546 commands were skipped as unsafe to run, mostly `git log | grep` and test runs.

### Results

| Model | Solved (of 40) | Searches | Piped to `head` | Cap filled | Moved on | Hid a file the fix changed |
|---|---:|---:|---:|---:|---:|---:|
| Claude Opus 4.5 (high) | 31 | 334 | 146 (44%) | 40 | 20 | 16 |
| Claude Opus 4.6 | 31 | 202 | 86 (43%) | 17 | 13 | 6 |
| GPT-5.2 (high) | 30 | 451 | 334 (74%) | 18 | 15 | 5 |
| MiniMax M2.5 (high) | 30 | 412 | 170 (41%) | 39 | 24 | 9 |
| Claude Sonnet 4.5 (high) | 29 | 582 | 256 (44%) | 53 | 30 | 17 |
| GLM-5 (high) | 29 | 605 | 274 (45%) | 63 | 37 | 19 |
| Kimi K2.5 (high) | 29 | 511 | 212 (41%) | 64 | 28 | 18 |
| DeepSeek V3.2 (high) | 28 | 1,207 | 395 (33%) | 137 | 82 | 24 |
| Gemini 3 Flash (high) | 28 | 597 | 73 (12%) | 30 | 13 | 3 |
| Claude Haiku 4.5 (high) | 27 | 782 | 321 (41%) | 71 | 48 | 20 |
| GPT-5 mini | 21 | 138 | 13 (9%) | 4 | 3 | 2 |
| Gemini 3 Pro (high) | n/a | 440 | 12 (3%) | 10 | 5 | 3 |
| **All 12** | | **6,261** | **2,292 (37%)** | **546** | **318 (58%)** | **142** |

The last column counts only the 493 searches that could be re-run. Outputs: [`frontier_runs.jsonl`](frontier_runs.jsonl) (per run) and [`frontier_capped_rerun.jsonl`](frontier_capped_rerun.jsonl) (per capped search). The published copy omits each command's text and search pattern, because the runs belong to the teams that submitted them. [`capped.py`](capped.py) and [`rerun.py`](rerun.py) regenerate the full rows from the public runs.

- **Silent capping is routine.** Over a third of all searches were piped into `head`. GPT-5.2 did it to 74% of its searches, and the Gemini models and GPT-5 mini rarely did.
- **When the cap fills, it nearly always hides something.** Re-run without the cap, 434 of 493 capped searches had more results, and 142 hid a file that the reference fix changes, across 33 of the 40 tasks. After a filled cap, agents did not repeat or widen the search within six commands in 58% of cases. That measures going back to the same search, not whether the sample was enough for the next step.
- **Agents usually name the needed file another way.** In only 13 runs was a hidden file never named anywhere in the run. All 13 are in three tasks that 0 or 1 of the 11 models with usable per-task results solved (`sympy__sympy-16597`, `pylint-dev__pylint-4604`, `pylint-dev__pylint-8898`), whose fixes touch many files. In those tasks the cap cannot be separated from the difficulty of the task. In the other 30 tasks where a cap hid a fix file, every such file was named in another command. Named is not the same as read, and no run was repeated without the cap, so this is little direct evidence of harm, not evidence of no harm.

So in this sample the frontier models routinely accept partial search results without checking, and that is often where a needed file sits, but there is no evidence it changed an outcome. Their working habit of exploring from several directions covers for it.

### Model or harness?

mini-SWE-agent's long-output warning suggests `head`, and its 2.0 prompt includes an example piped into `head`. To separate the model from the harness, [`harnesses.py`](harnesses.py) reads the same 40 tasks from other submissions of the same models. Results are in [`cross_harness_capping.json`](cross_harness_capping.json).

| Model | Harness | Searches | Capped with `head` |
|---|---|---:|---:|
| Claude Opus 4.5 | mini-SWE-agent 1.16 | 289 | 39% |
| | mini-SWE-agent 2.0 | 334 | 44% |
| | live-SWE-agent | 315 | 40% |
| | Sonar Foundation Agent | 451 | 32% |
| Claude Sonnet 4.5 | mini-SWE-agent 1.13 | 467 | 39% |
| | mini-SWE-agent 2.0 | 582 | 44% |
| | Sonar Foundation Agent | 733 | 40% |
| Gemini 3 Pro | mini-SWE-agent 1.15 | 241 | 5% |
| | mini-SWE-agent 2.0 | 440 | 3% |
| | live-SWE-agent | 237 | 5% |
| GPT-5 | mini-SWE-agent 1.7 | 115 | 11% |
| | OpenHands | 400 | 25% |

The habit follows the model more than the harness. Claude Opus 4.5 stays between 32% and 44% across four harnesses, including Sonar's, whose prompt doesn't mention `head`. Gemini 3 Pro stays between 3% and 5%. The harness still shifts the rate: GPT-5 more than doubles under OpenHands.

Limits:

- **All of these harnesses search through a shell.** None in the data offers a dedicated search tool that reports truncation, where agent-written caps might not appear.
- **GPT-5.2 appears only in mini-SWE-agent 2.0,** so its 74% is untested elsewhere. GPT-5, measured here, is an earlier model.
- **OpenHands' Claude Opus 4.5 submission couldn't be measured,** because it logs actions as "Action: unknown" without the command.
- **These are capping rates only.** The re-run of what the caps hid was done only for mini-SWE-agent 2.0.

### Limits of the frontier sample

- **40 tasks.** Three hard tasks account for every case where a hidden file was never reached.
- **"Reached another way" means the file's name appears in some command.** Naming a file is not the same as reading the relevant part of it.
- **Re-runs use the base commit.** Agents searched their own edited working copy, so 12 re-runs found fewer lines than the agent saw.
- **No stated claims.** This part measures acting on partial results, not saying something is absent.

### Trace review

Counting can't say whether a cap mattered, only reading the next steps can. A random sample of 40 capped searches that hid files, rated by two independent reviewers, found **none where the agent's next step depended on full coverage**. The reviewers agreed on all 40. One case was a misdirection the agent recovered from. Details, rubric and ratings: [review/](review/README.md).

## What this says

- **Agents in this harness mostly do the right thing.** Three quarters of absence claims followed a search that covered the whole file. The viewer's explicit "(N more lines below)" marker and a cheap search command are probably why.
- **Unsupported claims are rare but real.** Gap claims come at about 1.5 per 100 runs, and about 3% of tasks saw at least one wrong one.
- **Most unsupported claims happen to be true.** An outcome-only evaluation would miss the problem: 161 of 189 distinct gap claims were correct, though nothing the agent had seen supported them.

## Limits

- **One harness and one model family.** SWE-agent flags partial views clearly and makes searching cheap. Harnesses that cut output silently, or frontier models, may behave differently in either direction.
- **The detector finds one phrasing family.** It catches explicit file-level claims. Absence assumed without being said ("Let's add the function", when it already exists) is not counted, so these are lower bounds on unsupported reasoning.
- **"Searched" is generous.** Any earlier search whose term contains the name counts, even one run on a different directory. This also makes the gap-claim count a lower bound.
- **Wrong is judged against the base commit.** Claims after the agent edited the file are excluded. A name inside a comment or string counts as present for "not used" claims.
- **About 21% of the dataset.** Shard 0 in full plus one block from each other shard, 781 of 3,591 tasks. 28 wrong claims is still too few to compare models, and the share of wrong claims depends heavily on which tasks are included.
- **The check is automatic.** It counts any occurrence of the name, so claims about a specific kind of thing ("module", "subclass") can be marked wrong when the name appears in another role. About 1 in 7 of the wrong claims I read were doubtful in this way.

### Optional uncapped replay

The root quickstart reads no third-party shell commands. The separate replay utility is intended for reviewed inputs in a disposable environment, without credentials or writable personal files. Its command filter is not a sandbox. New replay rows distinguish `ok`, `no_matches`, `unsupported`, `timeout` and `execution_error`. A failed pipeline stage invalidates the measurement even when a later stage returns success. Older checked-in runs retain their original labels and have not been remeasured.
