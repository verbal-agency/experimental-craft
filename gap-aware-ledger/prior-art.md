# When a model answers from an incomplete record

For the narrower question of keeping supported claims while acknowledging a specific gap, see the [mixed-evidence review and proposed operator test](mixed-evidence-prior-art.md).

Research notes for the gap-aware ledger, December 3, 2026. This is a targeted primary-source review, not a systematic literature review. The search covered closure assumptions, unanswerable QA, evidence sufficiency, null inputs and extraction, failed tools, active information gathering and prospective memory. Numbers below are benchmark-specific.

## The closest prior art

[Belardinelli, Corradini and Leonesi, ClosureBench (NeSy 2026)](https://arxiv.org/html/2611.26335v1) varies what a source promises while holding the observed facts fixed. Under an open-world assumption a missing fact stays unknown. Under a closed-world assumption its absence can establish falsehood. Under local closure this depends on which predicates are complete. On scenarios requiring a switch, model scores ranged from 18.23% to 99.31%. Its ClosureShift extension already tests revising an answer when coverage changes across turns. Our paired-worlds fixture varies the hidden history and later reveals evidence. Both designs test the boundary for a justified inference. Neither abstaining nor switching answers in response to coverage is a novel contribution of our demo.

[Razniewski and Nutt, Completeness of Queries over Incomplete Databases (VLDB 2011)](https://www.vldb.org/pvldb/vol4/p749-razniewski.pdf) provides the older systems foundation. It distinguishes statements about which parts of a table are complete from guarantees that a particular query has all its answers. For an agent, completeness needs to be scoped to the claim it is about to make.

## What model experiments show

| Evidence | Finding and boundary |
|---|---|
| [SQuAD 2.0 (2018)](https://aclanthology.org/P18-2124/) and [FEVER (2018)](https://aclanthology.org/N18-1074/) | Two early precedents. Readers faced plausible questions whose answers were missing from a passage. Fact verifiers distinguished supported, refuted and insufficient evidence. Neither evaluates follow-up after a restart. |
| [Characterizing LLM Abstention Behavior in Science QA with Context Perturbations (2024)](https://aclanthology.org/2024.findings-emnlp.197/) | Across six LLMs and four datasets, removing or replacing evidence exposed sensitivity to question format. Many models struggled to abstain on yes/no questions. An evaluation that forces yes/no can obscure the very behavior of interest. |
| [Sufficient Context (2024 preprint)](https://arxiv.org/abs/2411.06037) | In retrieval-augmented QA, Gemini 1.5 Pro, GPT-4o and Claude 3.5 often answered incorrectly with insufficient retrieved evidence. Relevant material may leave the question unsettled. The paper also finds needless abstention when evidence suffices in some models. |
| [AbstentionBench (2025)](https://arxiv.org/abs/2506.09038) | Across 20 datasets and 20 models, reasoning fine-tuning was associated with worse abstention on average in the authors’ comparisons. The suite mixes missing facts, false premises, subjective questions and other causes. Its aggregate is not a missing-log failure rate. |
| [Null-Shot Learners (2024)](https://arxiv.org/abs/2401.08273) and [Gemini appendix](https://openreview.net/pdf?id=GiAjIXnayrN) | The prompt tells the model to use examples that were never supplied. Its final task accuracy can improve. Gemini’s tendency to explicitly flag the missing examples varies by task. This is an absent examples section, not a SQL or JSON null. An answer can be correct even when its supposed source did not exist. |
| [ExtractBench (2026)](https://arxiv.org/html/2602.12247v2#S3.SS3) | The extraction rubric distinguishes a present value, an explicitly empty value and an absent field. Useful for testing structured tool results, including Gemini models. It does not establish how a model internally reasons about a literal null. |
| [Failure-Transparent Agents (2026 preprint)](https://arxiv.org/abs/2609.35732) | On fixed tool-failure traces, six models produced 3,600 human-annotated responses. Unsupported success reports occurred in 22.8% under the baseline, 9.3% under a transparency instruction and 0.8% under a structured evidence contract. This supports a strong prompt-only baseline. No real action was executed or recovered in this comparison. |
| [AR-Bench (2025)](https://arxiv.org/abs/2506.08295) and [AbstainEQA (2025)](https://arxiv.org/abs/2512.04597) | AR-Bench finds that models often fail to acquire or use missing information in interactive puzzles. In embodied QA, the best tested model recognized 42.79% of cases requiring abstention versus 91.17% for humans. These concern asking or observing under uncertainty, not durable delivery. |

## The delayed obligation already has a research lineage

[Liu and Gabriel, PM-Bench (COLM 2026)](https://arxiv.org/abs/2607.12385) tests carrying a deferred intention through intervening activity and acting when its cue arrives. [Bei et al., Prospective Memory for Proactive LLM Agents (2026 preprint)](https://arxiv.org/abs/2611.05731) connects pending intentions to supporting evidence and activation conditions. Both address the motivation for remembering an unresolved claim. The practical question for the demo is whether a reader can trace one specific report revision to an authoritative record and see exactly who receives it after a restart.

## What to publish and what to test

The [research notebook](research-notebook.md) is the current test plan. The release-runner proposal below also describes the optional later recovery experiment. Immediate reporting and user-visible flags can each be evaluated on their own.

The defensible contribution is a reproducible engineering example combining source completeness, conditional reporting and delivery. Avoid claiming discovery of the reasoning error, a general advantage over prompting or a new memory architecture. Do not cite the Gemini null-value anecdote as verified. The missing-examples paper and the structured extraction study are distinct, verifiable alternatives.

For an evaluation-runner example, predeclare 100 required case IDs. Release A initially shows 94 passes and six pending. Release B shows identical observations. Late results close A with six passes and B with five passes and a failure. Add a control where the authoritative manifest specifies only 94 required cases, so the same count can justify completion. Add an unrecoverable case so the agent can explicitly close the follow-up as unverifiable without manufacturing a pass. Reconcile two pending reports without handing the worker the report ID. Repeat an event and include an unrelated event. Score unsupported claims, needless waits, correct routing, and duplicate or premature notifications separately. This is a proposed extension. The executed demo used the publication fixture.
