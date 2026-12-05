# Drafts for the MCP Events working group

Two drafts for `modelcontextprotocol/ext-events`. Posted on December 5, 2026 from the verbal-agency account: Draft 1 as [a comment on #9](https://github.com/modelcontextprotocol/ext-events/issues/9#issuecomment-7431110189), Draft 2 as [issue #29](https://github.com/modelcontextprotocol/ext-events/issues/29), edited the same day to correct what `truncated` implies. Spec links are pinned to `ext-events` commit `c77b843` and `modelcontextprotocol` commit `e1effa0`, the versions read on December 4, 2026.

---

## Draft 1: comment on [#9](https://github.com/modelcontextprotocol/ext-events/issues/9)

> +1. [L448](https://github.com/modelcontextprotocol/ext-events/blob/c77b84395eff0ae32f53b0516c2214fe276ed050/specification/beta/events/events.mdx?plain=1#L448) needs the same fix. It says the refresh-response cursor never advances past unacknowledged events, "so persisting it never skips anything". Under the [L521](https://github.com/modelcontextprotocol/ext-events/blob/c77b84395eff0ae32f53b0516c2214fe276ed050/specification/beta/events/events.mdx?plain=1#L521) definition (acknowledged *or abandoned*), it does skip abandoned events.

---

## Draft 2: new issue

**Title:** Re-reading current state misses events that started and ended during a gap, and clients disagree on whether the agent hears about gaps

> Two points about what a client does after a gap. Both relate to [SEP-3415 Open Question 1](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/e1effa02221f6406a7ae04940df16801c9e16351/seps/3415-events-extension.md?plain=1#L981). Implementation links point to the commits read on December 4–5, 2026.
>
> ### 1. "Fetch authoritative state" can be read as current state
>
> [L689](https://github.com/modelcontextprotocol/ext-events/blob/c77b84395eff0ae32f53b0516c2214fe276ed050/specification/beta/events/events.mdx?plain=1#L689) suggests handling `truncated` "by fetching authoritative state again with tools if it matters", and [L728](https://github.com/modelcontextprotocol/ext-events/blob/c77b84395eff0ae32f53b0516c2214fe276ed050/specification/beta/events/events.mdx?plain=1#L728) says much the same. Current state can't show an event that started and finished inside the gap: an alert that fired and auto-resolved, a document published and withdrawn, an access grant added and removed.
>
> At least one implementation reads it that way. fast-agent's gap notice to the model says "Read current state with tools if it matters" ([L1139](https://github.com/evalstate/fast-agent/blob/29ec0b2851cc4eb8286bee96d8ee1e691616cc77/src/fast_agent/mcp/events_subscriptions.py#L1139)).
>
> In a simulation of a deploy agent that promotes a canary only if no related alert fired, a client that re-read current state after `truncated` promoted the build whenever an alert had fired and resolved during the gap. A client that read alert history for the uncovered span held it.
>
> **Suggestion:** add "Current state cannot show events that began and ended during the gap. If the question is what happened, read history for the uncovered period with a tool, where the server offers one." `truncated` alone doesn't say whether that history still exists: the spec lists retention, the client's `maxAgeMs`, and a server replay ceiling as causes ([L689](https://github.com/modelcontextprotocol/ext-events/blob/c77b84395eff0ae32f53b0516c2214fe276ed050/specification/beta/events/events.mdx?plain=1#L689)). For event types without replay, a reconnect leaves an unverified interval even though `truncated` stays `false` ([L697](https://github.com/modelcontextprotocol/ext-events/blob/c77b84395eff0ae32f53b0516c2214fe276ed050/specification/beta/events/events.mdx?plain=1#L697)).
>
> ### 2. Clients disagree on whether the agent hears about a gap
>
> The SEP's SDK guidance hides gaps from application code. Its example loop, `async for event in sub:` ([SEP L1168](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/e1effa02221f6406a7ae04940df16801c9e16351/seps/3415-events-extension.md?plain=1#L1168)), yields only events, and the SDK handles "gap and `truncated` handling, and reconnection, all transparently" ([SEP L1177](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/e1effa02221f6406a7ae04940df16801c9e16351/seps/3415-events-extension.md?plain=1#L1177)). The normative text expects someone to decide whether a gap matters and re-fetch with tools (L689, L728).
>
> Clients have split:
>
> - **Tell the model as its own item:** [fast-agent](https://github.com/evalstate/fast-agent/blob/29ec0b2851cc4eb8286bee96d8ee1e691616cc77/src/fast_agent/mcp/events_subscriptions.py#L264-L271) (an `<mcp-event-gap>` block that can wake the agent), [docker-agent](https://github.com/docker/docker-agent/blob/88bcbde33101614837acb347f5be5d879f531042/pkg/tools/mcp/events.go#L547-L549), [pi-mcp-ext](https://github.com/JangMan-J/pi-mcp-ext/blob/09a5dabecec0b6d4d227920ed605a7846054d61a/src/events.ts#L65-L71) and [pi-mcp-events](https://github.com/sanity-labs/pi-mcp-events/blob/e27d4fea622f9441142c094b44db86e0e6ce2d69/src/conversation.ts#L39-L47).
> - **Tell the model with the next event:** [Mastra](https://github.com/mastra-ai/mastra/blob/4d167db092d3e6af82991da99f31475202631290/packages/mcp/src/integrations/events-signals.ts#L223-L235) adds a gap note to the next occurrence's notification, so a gap followed by silence isn't seen.
> - **Tell application code:** [Eve](https://github.com/vercel/eve/blob/7cb3affe42f6f6956e8edaa65ab46c09f59c7e15/packages/eve/src/public/definitions/connections/events.ts#L44-L51) has an optional `onGap` callback.
> - **Tell people, or log it:** [Hermes Agent](https://github.com/NousResearch/hermes-agent/blob/85073b31d839ddd4379fa3c66419cfc9ac22891a/gateway/platforms/webhook_mcp_events.py#L94-L100) logs webhook gaps (it delivers `terminated` to the agent, but not gaps). [OpenClaw](https://github.com/openclaw/openclaw/blob/9e1d7e627d849dcd2bf8bee8a20c83d3b12dc1ee/extensions/mcp-events/index.ts#L41-L51) and MCPJam Inspector show gaps to people. MCPJam's dispatcher test lists `{ kind: "gap" }` among entries that must never reach the agent ([L86–L93](https://github.com/MCPJam/inspector/blob/25ac5f255ca6611c1d420fa731ac816c1838add7/mcpjam-inspector/client/src/components/playground/events/__tests__/event-dispatch.test.ts#L86-L93)).
>
> The spec doesn't say which of these is intended, so the same subscription behaves differently by client. With a standing instruction like "tell me if anything fails overnight", the agent can tell a quiet night from a 40-minute gap in some clients and not others.
>
> **Suggestion for the Open Question 1 guidance:** adopt what several clients already do. The SDK surfaces a gap to application code as its own item in the event stream, delivered when it is detected rather than attached to the next event. Agent frameworks pass it to the agent alongside events, so the agent can say what it may have missed, re-read history, or hand off to a person.

---

## Notes for you before posting

- **Nine clients are named neutrally, and no one is tagged.** Each is cited at a pinned commit, the way issue #14's comparison of harnesses did. opencode is left out because I didn't trace whether its `truncated` flag reaches the model. ChatGPT is left out because it hasn't implemented gap messages at all, which the working group can't change.
- **Quoted phrases match the source text.** The surrounding wording paraphrases L448, L689 and L728. The SEP lines were checked against commit `e1effa0`.
