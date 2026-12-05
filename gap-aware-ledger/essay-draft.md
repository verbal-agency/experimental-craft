# Silence is evidence only when you read everything

*Draft, December 4, 2026. Rewritten around the techniques in the [README](README.md). The earlier draft led with a single model miss that turned out to depend on an ambiguous fixture.*

At 08:05 the editor asks, "Can I tell the author their draft was never public?" The publishing agent can see a save receipt and a draft marked private. Overnight, its event stream dropped and reconnected. Nothing it received mentions a publication, so "no" is the easy answer. In one of the two histories I tested, the draft was public for four minutes.

The agent's most useful answer is "It's private now. I can't yet tell you whether anyone could have seen it overnight. I'll confirm once I've read the full history."

## Two kinds of claim

A positive claim needs one record. "It was published at 02:12" is proven by one receipt. A claim of absence or completeness needs full coverage of its subject and time window. "Never public overnight" is true only if the agent saw every event for that draft between 02:00 and 08:00.

Once you look for this, it is everywhere. A coding agent reads search results cut off at 250 lines and reports "nothing else calls this function". A research agent gets the top ten results and writes "no study has tested this". An ops agent's log query times out after one shard and it reports "no errors overnight". In each case the tool knew its answer was partial. A truncation flag, a next-page cursor or a timeout said so. The signal was dropped before the model wrote its sentence.

## What MCP already gives you

The beta [Events extension](https://github.com/modelcontextprotocol/ext-events/blob/main/specification/beta/events/events.mdx#cursor-lifecycle) to the Model Context Protocol has the right primitive. When a server resumes a subscription later than the client's cursor, it sets `truncated: true`, and webhook subscribers get a gap envelope. Heartbeats carry a cursor, so a quiet stream can be told apart from a dead one.

Three things are left to the client. The flag doesn't say which window was skipped. An event type without replay can't report a gap at all, so it reconnects with `truncated: false` even after losing events. And the client SDK runs the delivery loop, so the model sees only the events that arrive. The spec suggests re-reading authoritative state when a gap might matter. Deciding whether it matters means knowing which claim depends on the missing window.

Engineers have solved the same problem a level down. A [Kubernetes watch](https://kubernetes.io/docs/reference/using-api/api-concepts/#efficient-detection-of-changes) that falls too far behind must list again, and a stream processor tracks a watermark and has rules for late data. These techniques apply that discipline to the sentences an agent writes.

## The techniques

Have the runtime, not the model, track what was read. The small [adapter](gap_ledger/mcp.py) in this repository takes the MCP messages a client already handles and keeps the time spans it actually covered. It records a gap on `truncated`, on a gap envelope, and on any reconnect to an event type that can't replay. Coverage extends only as far as the last message received.

Check each claim of absence against that coverage. Keep the current snapshot apart from history: a fresh read settles "private now" and nothing about overnight. Hand the model one plain sentence naming the subject, the window and the reason, and let it write the report.

Block automatic actions that depend on an uncovered window. A model may add caution but can never remove it.

When the agent promises to follow up, store the question, the window, the evidence that would settle it and who asked.

## What the tests showed

In the MCP replay of the publication scenario, a client that reasoned from the events it received said "never public" in both histories. That was wrong in one of them. The coverage rule left the question open in both, blocked the confirmation, and settled it correctly once the agent read the authoritative history. That held for the event type without replay, where the server itself reported no gap.

I also asked four models to write release reports from identical receipts, 94 of 94 required tests versus 94 of 100. Claude Opus, Claude Haiku and GPT chose the right action in all 120 of their reports. The small Ministral model shipped 18 of 20 incomplete runs. Letting models write their own gap entries changed nobody's decisions, and the small model filed false "supported" entries. That is why the runtime should find the gap and the model should only word it.

The follow-up needs less machinery than I expected. A replay of the stored event log told the right person "blocked, three results still unknown" as correctly as a dedicated store of open questions did. The store does less work per event and keeps a history of revisions. It becomes necessary only when old events are deleted before the question is settled.

These are small, synthetic tests. They show the techniques work as built, not how often agents get this wrong in practice. The next test is the cheap one: give coding agents visibly truncated search output and count how often they still say "no other callers".
