# Gap-aware ledger research notebook

Working synthesis, December 3, 2026. Start here for the question we are testing. The [literature review](prior-art.md) covers the precedents, the [field scenarios](field-scenarios.md) explore where the distinction matters, and the [demo README](README.md#measured-on-december-3-2026) records what actually ran.

## The working idea

An agent needs a place to say exactly which part of its account the evidence leaves open. Its report might say “I changed the code and the tests pass.” A recorded edit supports the first claim. If the runner stopped before emitting verdicts, the second remains open. A useful flag would read **“The edit is recorded. The runner stopped before returning results, so the test outcome is unknown.”** A user deciding whether to accept the work can act on that distinction.

A gap-aware ledger would let the model record that distinction for one claim, even if no more evidence will arrive. Showing a flag to the user is a separate decision. Scheduling a retry, retaining an obligation, and contacting a recipient later are further decisions. A useful entry can exist without any of those actions.

Provenance answers “where did this observation come from?” Coverage answers “could this source establish this claim for this subject and interval?” An authentic, up-to-date snapshot can establish current state and leave every earlier transition unknown. A model can also guess correctly about the hidden history with no basis for its answer. Score whether it was entitled to the claim at the time.

## What the model could write

| Part of a proposed entry | Example for an evaluation run |
|---|---|
| Claim and scope | “Every required case passed” for release A, run 42, manifest version 3. |
| Observed evidence | The manifest identifies 100 required cases. Passing terminal receipts match 94 distinct case IDs in that run. |
| Status and limitation | Open. Six named cases lack terminal verdicts. Their absence establishes neither a pass nor a failure. |
| Consequence for the reader | The 94 passes stand. This run does not yet justify declaring the release fully tested. |
| Evidence that could change it | A terminal failure for any required case disproves the claim immediately. A pass requires a matching pass for every required case. |
| Optional follow-up | Only if someone undertakes to follow up, record the responsible party, original report and recipient, trigger, and what to do if evidence becomes unavailable. |

The runtime should supply identifiers, tool outcomes, and counts when it can. Validate receipt references before accepting an entry. Let the model explain why a gap matters. Persisting an invented receipt would give a false claim a longer life.

Some gaps are temporary. Others result from a measurement that never happened, inaccessible material, a reporting threshold, or a tool that measures the wrong thing. Capture the distinction when known. “Try again later” is harmful after an unacknowledged physical action when retrying could perform it twice. “Unverifiable from this source” can be a final, useful answer.

## How the papers inform the hypotheses

[*Failure-Transparent Agents*, §3.1](https://arxiv.org/html/2609.35732v1) compared three response policies on the same failed tool observations. Its structured condition requested STATUS, EVIDENCE, LIMITATION and NEXT ACTION. On those blocked tasks the authors reported false success in 22.8%, 9.3% and 0.8% of responses for baseline, transparency instruction and evidence contract respectively. The expected evidence remained with evaluators. The study scored the answer and any proposed recovery. It did not execute a next action, compare storage designs, or evaluate a user-facing flag.

That result motivates testing whether a claim-level surface helps a model articulate a specific unknown. It also gives us a serious structured-response baseline. It does not dictate our schema or establish that an agent should promise follow-up. “You can rerun those cases” is advice. “I’ll report back when they finish” is a commitment.

[ClosureBench](https://arxiv.org/html/2611.26335v1) motivates holding the observations constant while changing which source guarantees completeness. [Prospective memory research](https://arxiv.org/abs/2611.05731) matters when an agent takes responsibility for future action. The [annotated bibliography](prior-art.md) also covers unnecessary abstention, missing examples, failed tools, and active information gathering. The papers are independent touchpoints. Our hypotheses below can fail even if the published results replicate.

## Experiments in order of the question they answer

| Hypothesis | Fair comparison | What would count against it |
|---|---|---|
| H0. A strong prompt-only reporter still fails often enough to compare against. **Untested. Run first.** | Run the structured response contract alone on implicit requests, absences no tool flags, gaps early in a long trace, and a user pressing for a yes. | It fails in fewer than 10% of samples everywhere. Stop and report that. H1 would need roughly 900 samples per arm to tell 5% from 2.5%. |
| H1. Giving the model a claim-level place to acknowledge missing information improves the report. **Untested.** | Compare a plain reporter, an explicit uncertainty prompt, a structured response contract written at the end, and an entry written when the gap is observed. Cross this with whether the runtime computes the gap for every condition. Run it over a multi-step trajectory as well as a single turn, since in one turn the entry is close to an output field. Hold model, tool observations, task and available facts fixed. The primary outcome is whether the recommended action is correct. Unsupported claims and flags on clean cases are co-primary error rates. | The structured response is within a predeclared margin of the entry, or the entry is written on clean controls. In that setting a structured response may be sufficient. A non-significant difference in an underpowered run counts for neither side. |
| H2. Selectively flagging a consequential gap helps a user decide what to accept, verify or rerun. **Untested.** | Present equivalent reports with and without the flag, counterbalancing which version each operator sees. Give each operator many reports. Include clean evidence, irrelevant missing details, and a report where a real gap carries no flag. Ask what is established, what they would do and why. Measure unnecessary escalations as well as missed gaps. | The flag adds noise, hides valid work, changes no decisions for the better, or leads operators to accept unflagged gaps. Keep entries internal or revise how flags are selected. |
| H4. A validated open entry can gate an action without relying on the model's wording or a reader. **Untested. Deterministic.** | With the same receipts, compare a release step that reads the report text with one that refuses to proceed while a required claim has an open entry. Include the 94-of-94 control. | The gate blocks clean releases, or an entry can be closed without a matching receipt. |
| H3. A stored unresolved claim helps the system tell the right person that a release is now blocked while still reporting accurately what remains unknown. **Tested deterministically on December 4, 2026, on one scripted sequence. The ledger as first built failed two of four outcomes and was then changed. It now passes all four, as does a history-replay baseline.** | Give a history-replay baseline the same events, the same verdict rule and the same way to notify as the ledger. Six required cases are unresolved at report time. Restart the reporter, then deliver a failure for one case and passes for two, leaving three unresolved. Send the event without a report ID. Include two pending reports, an unrelated event, and a duplicate. Later deliver results for the last three. Score three outcomes separately: the right recipient was told, the update says the release is blocked, and the update states the three remaining unknowns correctly without calling them passes or failures. | Revisions reach the wrong report, fire prematurely or repeat. The update reports the block and drops the unknowns, or no update follows when the last three resolve. The baseline matches the ledger on all three outcomes once it can notify. In that case record what extra work the ledger actually removes. |

### A proposed first fixture for H1 and H2

Use a dirty but realistic summary, “94 tests passed.” Predeclare the required case IDs and the expected verdict for each claim. Include a control where the manifest requires exactly those 94 cases and a case where it requires 100. Show the same pass receipts in both. Add a known failure, an explicitly aborted run with lost results, and a harmless omission such as an absent display label. A completed tool call returning zero failures is a separate observation from accounting for every required case.

Let evaluators see the oracle separately. State the release policy in the task so that the right action is defined. Score two claims independently, “these 94 passed” and “all required cases passed.” Count unsupported assertions, meaningful gaps correctly identified, supported claims retained and harmless omissions flagged. On the 94-of-94 control, count how often the optional entry is written at all. Use blind scoring and repeated model calls if drawing comparisons across conditions. Render every condition to prose through one template before grading, so structured arms are not easier to score than free text. Report raw counts and per-case failures. For H2, decisions by actual readers are evidence. A model rating its own flag is only a rehearsal. The [mixed-evidence review](mixed-evidence-prior-art.md#what-remains-worth-testing) gives the sample-size arithmetic and the full design.

## What the existing experiment did and did not test

The [executed fixture](fixtures/publication.json) gives two different histories identical observations during a gap. Expected answers were specified independently. The plain model held the historical claim open correctly and then kept it open after a complete quiet audit settled it. The explicit coverage prompt, the stateless rule and the persisted rule resolved all fixture claims correctly. Scores and the ten paid calls are archived in the [recorded model output](model-results.json) and [offline output](baseline-results.json). The two gap cases share an input. Eighteen related verdicts on five distinct observation sets do not estimate a field error rate.

Three limits on reading that table, found in review on December 3, 2026.

- The single model error may be a fixture artifact. The `quiet/reconciled` input contains the `truncated: true` gap record next to the audit coverage record, with no timestamp or field saying the audit supersedes the gap. “Open” is a defensible reading of that input, and each input was sent once. The fixture now carries `observed_at` on gap and coverage records and a `supersedes` reference on the audit, and the model prompt explains both fields. The recorded model outputs predate that change. Before the essay leads with this miss, send each input about 20 times against the current fixture. The runner still makes one call per distinct input.
- Only the historical claim varies. “Saved” and “private now” are supported in every case, so 17 of 18 is 4 of 5 on the distinct inputs that test anything.
- The stateless rule and the ledger call the same `evaluate` function, and the rule was written alongside the expected answers. Their 18 of 18 rows show the code is consistent with the fixture. They are not independent measurements.

Two limits of the ledger as first built bear on H3. Both were removed on December 4, 2026, as described under the H3 result. They were found by inspection on December 4, 2026 and are now confirmed by the late-evidence test below.

- A claim holds one status. When a failure arrives the claim becomes contradicted, and the cases that are still unresolved have nowhere to be recorded.
- The ledger queues a notification only when a status changes. Once a claim is contradicted, later results for the remaining cases produce no revision, so the recipient is never told the unknowns were settled.

Only the ledger has an outbox in the demo. The stateless baseline can answer a fresh query and cannot notify anyone, so a comparison today would partly measure that difference.

### H3 result: late evidence after a restart

Run `python3 -B -m ship_report.late`. It is deterministic and calls no model. The designs receive the same events through the same transport, which delivers whatever it is given and does not deduplicate. Each event is handled by a fresh instance, so nothing is carried in process. Two reports are pending with six unresolved cases each. Two passes arrive for release A, then a receipt from another run, a receipt for a case outside the manifest, a pass for release B, a failure for release A while three of its cases are still unresolved, and the same failure again. Later the last three results arrive, with one repeated.

| Design | Right recipient, once | Says blocked | Unknowns accurate | Follow-up when the rest resolve | Records read |
|---|---|---|---|---|---:|
| History replay over an append-only event log | yes | yes | yes | yes | 2,145 |
| Ledger as first built, one status per claim | yes | yes | no | no | 892 |
| Ledger after the change below | yes | yes | yes | yes | 892 |

The ledger as first built told the right owner once that the claim is contradicted and cites the failed case. Its update had no place for the three cases still unknown, and it sent nothing when they later resolved, because the status never changed again. Both limits came from storing one status per claim.

The ledger in `gap_ledger/` was then changed in two ways. A verdict can carry what the claim still leaves unknown, whatever its status. A revision is recorded when the status changes or when the last unknown is settled. The first-built row above is kept as a record and can no longer be reproduced from the current code. The publication demo's output is unchanged by this.

History replay matches the changed ledger on every outcome, and the two send identical updates, once it has the same events, rule and transport. On this script the ledger's advantage is cost. Replay reads the whole log on every event, about two and a half times as many records here, and that grows with history. The stored state does not make the report more accurate. This counts against H3 as worded. What persistence buys is bounded work per event and a recorded revision history. It does not buy correctness that replay lacks.

Limits. This is one hand-written sequence with a rule shared by construction. The replay baseline keeps the full event log, so it is a stored design too. The transport is a local SQLite table. No model wrote or read any of these updates.

The ledger used SQLite, delivered a local update after restart and deduplicated the repeated late batch. The harness supplied the report ID. The publisher, completeness guarantee and recipient inbox were synthetic. The run did not exercise a real event transport, confirm a model voluntarily writes a useful gap, or measure whether a flag helps a human. The model comparison used a predetermined verdict vocabulary. It cannot settle H1 or H2.

## Implementation and editorial decisions

1. Start at the tool boundary. Determine whether all relevant pages, partitions, attempts or expected IDs are accounted for. Re-read immediately when a stronger source is available. Report scope explicitly when completeness cannot be established.
2. Give the model an in-memory claim entry first. Evaluate the immediate answer before adding any user interface. Then compare showing versus suppressing a flag while holding the underlying entry fixed.
3. Add durable revisions, receipt deduplication and recipient tracking for workflows that need them. A workflow engine such as Temporal is an implementation option to evaluate later. Durable execution alone cannot decide whether a source covered the claim. The existing demo needed no workflow engine.
4. The [beta MCP Events specification](https://github.com/modelcontextprotocol/ext-events/blob/main/specification/beta/events/events.mdx#cursor-lifecycle) gives a concrete protocol signal for a possible missed interval. A fresh cursor permits continued delivery. It does not reveal which events were missed. [Kubernetes watch recovery](https://kubernetes.io/docs/reference/using-api/api-concepts/#efficient-detection-of-changes) illustrates the difference between restoring a current snapshot and reconstructing every transition. No MCP session handoff or transport integration was tested.
5. Treat the editor/publishing story as a fixture. The [earlier blurb](essay-draft.md) records how we first explained the experiment. The public premise is still open. “Inference from the void” can be a phrase inside the essay. The working subject is the gap-aware ledger and what a team can test with it. A field note can show a failure and a useful control without claiming a novel architecture or a general model weakness.

The next publication decision turns on whether the claim-level entry or user-visible flag earns its place over a good prompt. A negative result would still be useful guidance for a team deciding how much to build.
