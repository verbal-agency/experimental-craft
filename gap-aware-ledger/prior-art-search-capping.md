# Prior art: agents acting on truncated search results

Review of December 5, 2026, for the search-capping post and the frontier-model study in [trajectories](trajectories/README.md#frontier-models-swe-bench-verified-submissions). It is a targeted search, not a systematic review: web searches, then reading the abstract or full text of each source cited. Two sources the search turned up could not be confirmed and are left out.

## Bottom line

The phenomenon is known. Practitioners complain about it, harness designers warn against silent truncation, and at least one benchmark paper documents an agent treating a capped result as complete. The recommended fix, reporting how much was cut, is established guidance and already implemented in some tools.

What I did not find is a **measurement**: how often frontier agents cap their own searches, how that varies by model, what the caps actually hid, and whether it changed outcomes. That is the contribution. It is an empirical finding about a known risk, not a discovery.

## What is already known

| Source | What it shows | Relation to our work |
|---|---|---|
| [SWE-agent paper](https://arxiv.org/abs/2405.15793), Yang et al., 2024, and its [interface docs](https://princeton-nlp.github.io/SWE-agent/background/aci) | The SWE-agent search commands list matching files succinctly, and withhold results above a limit, telling the agent to narrow its query. | Interface designers have treated over-long search output as a design problem since 2024. It is why the older dataset's agents usually searched before claiming absence. |
| [Vercel Academy, "Tool output design"](https://vercel.com/academy/build-ai-agent-harness/tool-output-design) | Guidance for harness builders: give every tool an output cap, cap grep at 50 matches and return the total count, and surface a truncation message the model can act on. | This is our proposed fix, already published as best practice, for tools the harness controls. |
| [Cursor forum, February 2026](https://forum.cursor.com/t/cursor-cuts-terminal-output-in-commands/153123) | A user reports that the agent frequently uses `head`, `tail`, `grep` and redirection. The vendor replied that this reduces token use and is not a bug. | The behaviour is visible to users, and vendors see it as intended. |
| [WorkBench Revisited](https://arxiv.org/abs/2606.13715), June 2026 | A documented failure, "Trusting a truncated search result": a tool returns at most five results, the docstring says so, five come back, and the model assumes it has seen them all. | The same failure, with a harness-imposed cap the model was told about. Reported as a case, not measured. |
| [Information attrition in agent harnesses](https://arxiv.org/abs/2610.36114), 2026 | In one fault-diagnosis agent, a third of tool results were cut by the harness before the model saw them, and accuracy tracked which fields were lost. | Measures truncation done *by the harness*, with causal experiments. Ours is truncation the *agent* chooses. |
| [Interpreting Coding Agents Through Their Behavioral Trajectories](https://arxiv.org/abs/2611.17440), Nebius, November 2026 | Parses 143,209 runs from 117 models. Its parser tags reads as full-file or bounded (`sed -n`, `head`). An example shows Claude Opus 5 "constrained its search outputs" with `grep -rn … \| head -n 20`. | The closest large-scale work. It records bounded reads as a behavioural trait, and its example presents capping as efficiency. It does not check what the caps hid. |
| [Illusory completion in search agents](https://arxiv.org/abs/2602.07549), February 2026 | Web-search agents declare a task complete with a constraint still unverified in up to 48% of their *correct* answers. An "Epistemic Ledger" tracks what retrieved pages establish. Showing agents each constraint's state raised accuracy by 4.4 to 16.1 points. | Close prior art for two other parts of this project: the "right by luck" finding, and the ledger idea. Notably, it found that showing the agent the evidence state helped. |

Harnesses differ on this. opencode's own grep tool appends "Results are truncated: showing first N results" (read in its source at commit `3809c86`). mini-SWE-agent, the harness in our sample, warns about long output and suggests `head`, `tail` or `sed`.

## What appears to be new

As far as this search found:

1. **Per-model rates of self-imposed capping across frontier models on one harness.** GPT-5.2 capped 74% of its searches and Gemini 3 Pro 3%, with 37% overall.
2. **Ground truth for what the caps hid.** Re-running 493 capped searches without the cap: 434 had more results, and 138 hid a file the reference fix changed.
3. **The consequence was small on benchmark tasks.** On 37 of 40 tasks, agents reached every hidden file another way.
4. **The harness's own warning nudges agents toward silent caps.**

## What this changes in the drafts

- **The search-capping post must not imply discovery.** It should say that practitioners and harness designers already know the risk, cite the Vercel guidance and WorkBench Revisited, and present the contribution as measurement.
- **The "cheap fix" is existing guidance.** It applies directly to tools a harness controls. For `| head` inside a shell command the agent writes itself, the harness never sees the full output unless it rewrites or wraps the pipeline. That is the open design problem, and it is the more useful point to make.
- **The investigation post should cite illusory completion.** It is the nearest precedent for both "right by luck" and the ledger. Its positive result, that showing agents the state of their evidence improved accuracy, is a counterweight to our finding that model-written entries didn't help.
- **The 143k-trajectory study is the obvious next dataset.** Its parser already separates bounded from full reads across 117 models. Our re-run method could be applied there to test whether these rates hold outside one harness.
