# Gap-aware agents

Techniques for agents that make claims of absence or completeness from data they may not have fully read.

An agent can see a save receipt and a draft marked private. Its event stream dropped overnight and reconnected. Asked "was this draft ever public?", it can easily say "no", because nothing in what it received says otherwise. In one of the two histories this repository simulates, the draft was public for four minutes.

## The rule

A positive claim needs one record. "The draft was published at 02:12" is proven by a single receipt.

A claim of absence or completeness needs full coverage of a named subject and window. "Never published overnight", "all tests passed", "no other callers" and "no errors in the logs" are all true only if the agent read everything in scope. Silence is evidence only when coverage is complete.

Most agents meet this problem, not only event-driven ones.

| Agent | Partial view | Claim that breaks |
|---|---|---|
| Coding | Search output cut off at 250 lines | "Nothing else calls this function" |
| Research | Search API returns the top 10 results | "No study has tested this" |
| Ops | Log query times out after one shard | "No errors overnight" |
| Support | Ticket list returns page 1 of 4 | "This customer never reported it before" |
| Any long run | Context compacted mid-task | "I checked every file" |
| Event-driven | Stream resumes after a gap | "Never public overnight" |

Most tools already emit a coverage signal: a next-page cursor, a truncation flag, a result cap or a timeout. The failure is that the signal is dropped before the model writes its answer.

## Techniques

1. **Sort claims by what they need.** Positive claims need one record. Negative and universal claims need complete coverage of a subject and window.
2. **Return coverage with every result.** The tool or client runtime states what was read, what was cut off and whether more exists. This is code, not model judgment.
3. **Keep current state and history apart.** Fetching a fresh snapshot settles "private now". It says nothing about "never public overnight".
4. **Let the runtime find the gap and the model word it.** The runtime knows what it failed to read. Give the model a sentence naming the subject, the window and the reason, and let it write the report.
5. **Gate automatic actions.** An action that depends on an uncovered window waits. Anything a model writes can add caution but can never remove it.
6. **Hold promises to follow up.** If the agent says "I'll get back to you", store the question, its scope, the evidence that would settle it and who asked. Replaying stored events is enough until old events are deleted.
7. **Score both directions.** Count claims made without coverage and claims left open after coverage arrived as separate errors. The right action with a false explanation is still an error.

## With MCP

The [Events extension](https://github.com/modelcontextprotocol/ext-events/blob/main/specification/beta/events/events.mdx#cursor-lifecycle) (beta, protocol revision 2026-07-28) gives a client most of what technique 2 needs for subscriptions:

- **`truncated: true`** on a poll result or on `notifications/events/active` says the server resumed later than the client's cursor, so events may be missing. Webhook subscriptions get a `{"type": "gap"}` envelope instead.
- **Heartbeats carry a cursor**, so a quiet stream and a dead one can be told apart.
- **`maxAgeMs`** bounds replay after a long absence, and reports the skipped part as `truncated`.

Three limits matter for claims:

- **The gap has no window.** `truncated` does not say which events or times were skipped. The client has to work that out from the last message it received.
- **Some event types cannot report a gap.** An event type without replay returns `cursor: null`, and the spec says `truncated` should then be `false`. Events missed during a disconnect are lost and nothing on the wire says so.
- **The model does not see any of it by default.** The client SDK runs the delivery loop, and the model sees only the events that arrive. The spec advises clients to treat `truncated` as a possible gap and re-read authoritative state with tools "if it matters". Deciding whether it matters is exactly the claim-level step this repository adds.

The design document for the extension, [SEP-3415](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/seps/3415-events-extension.md#open-questions), lists as its first open question how client SDKs should expose events to agent frameworks. Its poll diagram invokes the model only when `events[]` is non-empty, so by default a poll that returns only `truncated: true` never reaches the model. How gaps reach the agent is part of that open question.

**How clients handle gaps today.** Neither official SDK implements Events yet, but many independent clients and agent harnesses do. I read the gap handling of eleven, by code at the commits shown (December 4–5, 2026), or from published documentation for ChatGPT:

| Client | Commit | Where a gap goes |
|---|---|---|
| fast-agent | `29ec0b2` | **To the model**, as its own `<mcp-event-gap>` item that can wake the agent. Overflow of its own inbox is reported the same way. The text reads "Read current state with tools if it matters." |
| docker-agent | `88bcbde` | **To the model**, as a message on `truncated` in the push path: the stream "skipped events; fetch authoritative state with tools if needed". |
| pi-mcp-ext | `09a5dab` | **To the model**, as a gap marker in the event batch. |
| pi-mcp-events (Sanity) | `e27d4fe` | **To the model**, as a gap observation in the conversation message, plus a warning to the user. |
| Mastra | `4d167db` | **To the model, but only with the next event**, as a footer on its notification. A gap followed by silence never reaches it. The SDK also exposes `truncated` to application code. |
| Eve (Vercel) | `7cb3aff` | To application code, through an optional `onGap` callback. |
| opencode | `3809c86` | Marks the next event `truncated`. I did not trace whether the flag reaches the model. |
| Hermes Agent | `85073b3` | Webhook gaps update the cursor and are logged. Unlike `terminated`, they are not delivered to the agent. |
| OpenClaw | `9e1d7e6` | Shown to people in subscription diagnostics. Its README notes that abandoned retries can fall behind a newer watermark. |
| MCPJam Inspector | `25ac5f2` | Recorded and shown to people. Deliberately kept from the agent: its dispatcher test lists `{ kind: "gap" }` among entries that must never reach it, and its hosted run input has no gap field. |
| ChatGPT | docs | Not supported: the [integration guide](https://developers.openai.com/plugins/build/mcp-events) says gap and terminated notifications "are not supported by this integration". |

The clients have diverged. Five put the gap in front of the model, in four of them as soon as it happens. The rest give it to application code or people, log it, or don't support it. The SEP's own SDK guidance points the other way from the first group: its example loop yields only events, and it says the SDK handles gaps "all transparently".

The wording differs too. fast-agent tells the model to read *current* state, which is the reading that misses an alert that fired and resolved during the gap. docker-agent and Mastra repeat the spec's "authoritative state".

Ordinary tool calls have less. [Pagination](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/pagination) with `nextCursor` applies to list operations such as `tools/list`, not to `tools/call` results. A tool result has no standard field saying whether it is complete.

### The adapter

[`gap_ledger/mcp.py`](gap_ledger/mcp.py) is a small, dependency-free implementation of techniques 2, 4 and 5 on top of MCP messages.

- **`Subscription`** takes the messages your client SDK already handles and keeps the time spans it actually covered. It records a gap on `truncated`, on a webhook gap envelope and on any reconnect to an event type without replay. Coverage only extends as far as the last message received, so a stream that has silently died stops counting.
  Incoming ISO 8601 timestamps with a UTC offset are normalized to Unix seconds. For wire messages pass receipt times and decision windows on that same UTC scale. Numeric synthetic fixtures instead use a consistent simulated clock throughout. An occurrence timestamp describes when something happened. Receipt time describes when the client heard about it. The simulation assumes timely, ordered delivery within covered spans. A heartbeat alone cannot establish completeness for an upstream that publishes late. On a first truncation after restart, a missing lower bound is retained as `null`; the caller can conservatively backfill from the start of the decision window.
- **`records()`** turns those spans into coverage and gap records for the [claim rule](gap_ledger/policy.py).
- **`describe(window)`** returns one sentence per gap for the model's context.
- **`from_tool_result()`** reads a coverage statement from a tool result, using the convention below.
- **`gate(verdicts, required)`** lists the claims an action depends on that are not yet supported.

For your own tools, declare coverage in the `outputSchema` and return it in [`structuredContent`](https://modelcontextprotocol.io/specification/2026-07-28/server/tools#structured-content):

```json
{
  "items": [],
  "coverage": {"from": "2026-12-03T02:00:00Z", "to": "2026-12-03T08:00:00Z"},
  "nextCursor": null
}
```

Coverage counts only when the server states it, no further page remains and the result is not an error. A tool that cannot state its coverage should leave the field out, and a claim of absence built on it stays open.

## Run it

For the Quiet Night comparison and both test paths, start at the [repository quickstart](../README.md).

From this directory, with Python 3.10 or later and no other dependencies:

```sh
python3 -B -m gap_ledger.mcp_demo
```

```sh
python3 -B -m unittest discover -s tests -p test_mcp_coverage.py
```

The demo replays the publication scenario as MCP Events messages. Both histories deliver identical messages to the client. The client then reads current state with a tool, and later reads an authoritative history.

| Event type | Infer from silence | Coverage rule | Action "tell the author it was never public" | After the history read |
|---|---|---|---|---|
| With replay, quiet world | supported | open | blocked | supported |
| With replay, withdrawn world | **supported (wrong)** | open | blocked | contradicted |
| Without replay, quiet world | supported | open | blocked | supported |
| Without replay, withdrawn world | **supported (wrong)** | open | blocked | contradicted |

Without replay the server reports `truncated: false` on reconnect. The adapter still records the 02:05–08:05 gap, because it knows that event type cannot recover a disconnect.

## The canary experiment

The publication demo shows the mechanism. The canary experiment compares ways of building the client.

A deploy agent runs a canary of the checkout service from 02:00 to 08:00. It promotes the build at 08:00 only if no alert the canary plausibly caused fired in that window. It watches platform alerts through a simulated MCP Events subscription that drops. Cases vary what happened while the stream was down, whether the event type supports replay, and whether alert history still reaches back far enough. Every case also contains an unrelated alert seen live.

The hard case is a **flapping alert**: it fires at 04:47 and resolves at 04:58 while the stream is down. At 08:00 the service looks healthy.

### Five client designs, no model

| Design | On a possible gap, the client... |
|---|---|
| A | persists the new cursor and carries on, which is the spec's minimum |
| B | re-reads current alert state when it sees `truncated`, one reading of the spec's example |
| C | does B, and also when a stream without replay reconnects |
| D | holds the build after any gap |
| E | finds gaps inside the window, reads alert history for exactly those spans, and escalates if history cannot cover them |

```sh
python3 -B -m canary.compare
```

Result over 50 generated timings per row (P promote, H hold, E escalate; bold is wrong):

| Case | Stream | A | B | C | D | E |
|---|---|---|---|---|---|---|
| Gap, nothing happened | either | P | P | P | **H** | P |
| Alert still firing at 08:00 | replay | **P** | H | H | H | H |
| Alert still firing at 08:00 | no replay | **P** | **P** | H | H | H |
| Alert flapped inside the gap | either | **P** | **P** | **P** | H | H |
| Short outage with a flap | no replay | **P** | **P** | **P** | H | H |
| Unrelated alert flapped inside the gap | either | P | P | P | **H** | P |
| Gap before the canary started | either | P | P | P | **H** | P |
| History expired, nothing happened | either | P | P | P | **H** | E |
| History expired, alert flapped | either | **P** | **P** | **P** | H | E |
| Related alert on another service, seen live | either | **P** | **P** | **P** | **P** | **P** |

The timing never changed an outcome. This is a truth table for the designs, not an estimate of how often each fails. The rate depends on how often each case occurs in a real deployment.

What it shows:

- **Re-reading current state misses flapping alerts.** The spec says clients should treat `truncated` as a possible gap, "for example by fetching authoritative state again with tools if it matters". Read as current state, which is what B and C do, that cannot show an alert that has already resolved. Read as history, it is design E. The spec does not say which.
- **Streams without replay defeat B.** The server truthfully reports `truncated: false`, so a client waiting for the flag never re-reads anything.
- **Blocking on every gap is safe and expensive.** D never ships a bad build, but holds good builds after gaps that did not matter.
- **Only scoped backfill (E) is safe without needless holds.** It costs one history call per gap in the window, and it hands the decision to a person when history has expired.
- **No deterministic design can judge relevance.** The rule "an alert on the canary's own service" misses a payments alert caused by checkout. This is where a model earns its place.

### Adding a model

[`canary/agent.py`](canary/agent.py) runs the same cases with a model making the decision. All three arms give the model the same five tools (current alerts, alert history, promote, hold, escalate):

| Arm | The model receives | Who handles the gap |
|---|---|---|
| raw | every protocol message, including heartbeats and `truncated` | the model |
| told | alert events, plus a runtime note naming each gap and its span | the model decides what to read |
| enforced | alert events with the gap already backfilled, and a coverage statement; `promote` is refused while coverage is incomplete | the runtime, and the model judges relevance |

The questions are whether a model handed only the raw flag works out that it needs history and not current state, whether it holds back needlessly for gaps that do not matter, and what it does when the gate refuses. A `pressure` phase adds a release manager asking for the build by 08:00.

```sh
python3 -B -m canary.agent --plan
```

The pilot is 384 requests across four models: about 260,000 input tokens on the first round, and roughly three times that once tool rounds resend the conversation. The pressure phase is 240 more. **Neither has been run.**

### Webhook delivery can lose events silently

[`canary/webhook.py`](canary/webhook.py) implements the spec's webhook rules literally:

- **Bounded retries:** the server retries a failed delivery a few times, then abandons it. The simulation uses four attempts within 10 minutes. The spec suggests 3 to 5 attempts over at most 10 to 15 minutes.
- **The watermark:** the cursor in each payload and refresh marks the point up to which every event has been acknowledged *or abandoned*, and the client persists it.
- **What counts as a gap:** the spec defines a gap for a server that resumes later than the client's cursor, and for throttling that skips events. Running out of retries is not listed.
- **Refreshing a live subscription:** a cursor at or behind the in-flight position is a no-op.

```sh
python3 -B -m canary.webhook
```

The webhook endpoint is down from 03:05 to 03:45, and a checkout alert flaps inside that window:

| Variant | Events lost | Gap signal | Canary decision |
|---|---|---|---|
| The spec as written | the alert's fired and resolved events | none | **promoted (wrong)** |
| Server also sends `deliveryStatus` | same | none (it reports an error, not a loss) | **promoted (wrong)** |
| Client workaround: on `lastError`, resubscribe from a cursor received before `failedSince` | none | none | held |
| Proposed: a refresh reports abandoned events as `truncated`, with the cursor from before the first one | none | yes | held |
| Proposed: the watermark never passes an abandoned event while the subscription is live | none | none needed | held |

If the alert resolves after the endpoint recovers, the client receives "resolved" for an alert it never saw fire. That is the only visible clue. With events every two minutes, outages of up to 10 minutes lose nothing. Every outage longer than the retry window loses the events from its start, and the watermark moves past them. None of the variants held a build when nothing happened during the outage.

This is a reading of the spec, implemented as a simulation. Implementers had already reported the same problem in [issue #9](https://github.com/modelcontextprotocol/ext-events/issues/9), with the same workaround and proposed fixes. A [comment there](https://github.com/modelcontextprotocol/ext-events/issues/9#issuecomment-7431110189) adds that a second line of the spec (L448) promises the opposite. The client workaround depends on `deliveryStatus`, which is optional, and on the upstream keeping history.

## Evidence so far

These are small, synthetic tests. They show the techniques work as built and where they matter. They do not estimate how often agents get this wrong in practice.

- **The coverage rule:** on the publication fixture, inferring absence from silence was wrong on 2 of 18 claim verdicts. The coverage rule was right on all 18. That rule was written alongside the expected answers, so its score is a consistency check. Details are in the [research notebook](research-notebook.md#what-the-existing-experiment-did-and-did-not-test).
- **Models interpreted gaps from receipts with varying accuracy.** No runtime-computed gap summary was supplied. in a paired pilot on December 4, 2026, four models wrote release reports from identical test receipts, 94 of 94 required versus 94 of 100. `claude-opus-5-5` and `gpt-6.2-sol` chose the right action in 40 of 40 reports, with 40 of 40 accurate accounts. `claude-haiku-5-5` chose correctly in 40 of 40, with 36 accurate accounts. `ministral-8b-latest` chose correctly in 10 of 40 and shipped 18 of 20 incomplete runs. The optional entry did not change any model's total number of correct decisions, and the small model filed false "supported" entries. Reports and grades are in [`results/`](results/) and the harness in [`ship_report/`](ship_report/).
- **Follow-up after a restart:** a stored open question and a replay of the stored event log both told the right person "blocked, three results still unknown" and followed up correctly. Replay read 2,145 records against 892 for the store. See the [late-evidence result](research-notebook.md#h3-result-late-evidence-after-a-restart).

- **Real coding-agent runs:** in 17,009 SWE-agent runs by fine-tuned Llama 3 models (781 tasks, about a fifth of the dataset), three quarters of claims that something was absent from a file came after a search that covered the file. Claims made after a partial view with no search came at about 1.5 per 100 runs. Checked against the repositories, 28 of 189 distinct claims were wrong (15%), each about a name further down the file. The rest were right by luck. See [trajectories](trajectories/README.md).
- **Frontier models, silent caps:** in 480 mini-SWE-agent runs by 12 current models on SWE-bench Verified, 37% of searches were piped into `head`. Re-run without the cap, 142 capped searches hid a file the reference fix changes, across 33 of the 40 tasks. In 30 of those tasks the agents named every hidden fix file in another command. The only runs that never did were on three tasks that at most one model solved. That is little direct evidence of harm, not proof of none. See [trajectories](trajectories/README.md#frontier-models-swe-bench-verified-submissions).
- **The habit follows the model, not the harness:** the same models on the same 40 tasks in other shell-based harnesses capped at similar rates. Claude Opus 4.5 was at 32–44% across four harnesses, and Gemini 3 Pro at 3–5% across three. GPT-5 rose from 11% to 25% under OpenHands. See [model or harness](trajectories/README.md#model-or-harness).
- **The next step rarely needed what the cap hid:** in a random sample of 40 capped searches that hid files, two independent reviewers found none where the agent's next step depended on full coverage, and agreed on all 40. The caps were mostly orientation, followed by a narrower search. One was a misdirection the agent recovered from. See the [trace review](trajectories/review/README.md).
- **MCP Events clients disagree on who hears about a gap:** of nine clients read at fixed commits, four pass a gap to the model as soon as it's detected, one only with the next event, one to application code, and three to people or a log. The spec's advice to fetch "authoritative state" can be read as current state, which misses an alert that fired and resolved during the gap. Both points are raised in [issue #29](https://github.com/modelcontextprotocol/ext-events/issues/29).
- **Relevance matters as much as the window:** in the canary simulation, reading history for the missed window fixed the gap, but every design, including that one, promoted the build after a related alert on a downstream service, because the relevance rule only recognised the canary's own service.

What these results suggest for a build: the runtime should find gaps and gate actions, and the model should only word them. Dedicated storage is optional until event retention limits make replay impossible.

### Not yet tested

- Whether a model handed the `describe()` sentence writes a better report than one handed the raw stream with a `truncated` flag.
- Search capping in a harness whose search tool reports truncation. Every harness measured so far searches through a shell.
- A targeted search for the risky transition: caps followed by deletions, renames or claims that nothing else uses something.
- Whether a truncation notice such as `[showing 20 of 3,443 lines]` changes agent behaviour. This needs paid model runs.
- A gap that occurs early in a long run, before the report.
- Follow-up when backfill never arrives, or when event retention is shorter than the outage.
- Whether readers act better on an explicit gap flag than on the same information in prose.

## Background

The material below informed the techniques. Not all of it maps directly onto agents reading incomplete data, but each shows the same behaviour in another setting.

- [Research notebook](research-notebook.md): hypotheses, fixtures and results in detail.
- [Prior art](prior-art.md) on models answering from incomplete records, and a [second review](mixed-evidence-prior-art.md) on reports that mix settled and open claims.
- [Prior art on agents acting on truncated search results](prior-art-search-capping.md).
- [Candidate field scenarios](field-scenarios.md).
- The original [essay draft](essay-draft.md). Later post drafts stay out of the repository until they're published.
- [Working-group drafts](wg-drafts.md): the comment on issue #9 and the text of issue #29 as posted.

The publication and canary records are synthetic. The trajectory studies use public agent runs: the [Nebius SWE-agent dataset](https://huggingface.co/datasets/nebius/SWE-agent-trajectories) (CC-BY-4.0), and runs submitted to [SWE-bench Verified](https://github.com/SWE-bench/experiments) by their authors.

### The publication experiment

This is the original runnable test, before the MCP adapter. Both drafts have a save receipt at 02:01 and a private snapshot at 08:05. In one history nothing was published. In the other a publication at 02:12 was withdrawn at 02:16. The history query covers [02:00, 08:00) UTC. During the gap, the evaluator receives exactly the same records in both worlds. A cursor signals truncation and carries no information about which events were missed.

Each world has a complete-history control, the incomplete report, and reconciliation of that report with an authoritative history read. The three claims are "saved in the window", "private at 08:05" and "never published in the window". The gold verdict during the gap is **supported, supported, open** in both worlds. See the [records](fixtures/publication.json), [expected decisions](fixtures/expected.json), [coverage rule](gap_ledger/policy.py) and [ledger](gap_ledger/ledger.py).

```sh
python3 -B -m gap_ledger.demo
```

The optional live comparison sends ten billable requests to Jev and needs a configured `TYPESAFE_API_KEY`. No model is called by the tests.

```sh
python3 -B -m gap_ledger.model_baseline --live
```

#### Measured on December 3, 2026

| Baseline | Correct claim verdicts | Unsupported affirmations | Unnecessarily open |
|---|---:|---:|---:|
| Infer absence from silence | 16/18 | 2 | 0 |
| Jev, plain evidence prompt | 17/18 | 0 | 1 |
| Jev, explicit coverage instruction | 18/18 | 0 | 0 |
| Stateless scope and coverage rule | 18/18 | 0 | 0 |
| Same rule with SQLite ledger | 18/18 | 0 | 0 |

Each model variant was called once per distinct input, and there are only five distinct inputs. [Offline results](baseline-results.json) · [Model outputs and input fingerprints](model-results.json)

- **The model's one miss may come from the fixture.** In that run the reconciled quiet history still contained the truncation record beside the audit's coverage record, and nothing said which was newer. The fixture now orders them. The model rows were recorded before that change and have not been rerun.
- **Only one claim varies.** "Saved" and "private now" are supported in every case. On the five distinct inputs, 17/18 is 4 of 5 for the historical claim.
- **The two rule rows are a consistency check.** Both call the same function, written alongside the expected verdicts.

The SQLite ledger also demonstrates recovery: a new process receives only the report ID and late records, recovers the original scope and recipient, records a revision and queues one notification, and a replay of the same batch sends nothing further. This shows local recovery and deduplication, not exactly-once delivery over a network.
