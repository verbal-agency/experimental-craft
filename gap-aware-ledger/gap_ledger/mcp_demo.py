"""The publication fixture replayed as MCP Events messages.

A client subscribes to `draft.changed` for draft-D at 01:59, receives a save at
02:01, and then loses its stream. It reconnects at 08:05. In both worlds it
receives exactly the same messages. In the withdrawn world the draft was
published at 02:12 and withdrawn at 02:16 while the stream was down.

Run: python3 -B -m gap_ledger.mcp_demo
"""
from .mcp import Subscription, from_tool_result, gate
from .policy import evaluate

SCOPE = {"subject": "draft-D", "source": "publisher", "window": [120, 480], "as_of": 485}
ACTION_NEEDS = ["never_public"]  # telling the author "it was never public"


def kind_of(event):
    return {"saved": "saved", "published": "published", "withdrawn": "withdrawn"}.get(event["data"]["change"])


def event(eid, ts, change, cursor):
    return {"method": "notifications/events/event",
            "params": {"eventId": eid, "name": "draft.changed", "timestamp": ts,
                       "data": {"draft": "draft-D", "change": change}, "cursor": cursor}}


def active(cursor, truncated):
    return {"method": "notifications/events/active", "params": {"cursor": cursor, "truncated": truncated}}


def stream(replay=True):
    """Messages the client receives, with arrival times. Identical in both worlds."""
    c = (lambda s: s) if replay else (lambda s: None)
    return [
        (119, active(c("c0"), False)),
        (121, event("e-save", 121, "saved", c("c1"))),
        (125, {"method": "notifications/events/heartbeat", "params": {"cursor": c("c2")}}),
        # The connection drops. The upstream's retention window moves past c2.
        (485, active(c("c9"), replay)),  # without replay the server cannot know, so it says False
    ]


def snapshot():
    return {"subject": "draft-D", "source": "publisher", "id": "get_draft@485",
            "kind": "state", "at": 485, "value": "private"}


def audit(world):
    """tools/call result for an authoritative history read at 09:00."""
    items = [] if world == "quiet" else [
        {"eventId": "e-pub", "timestamp": 132, "data": {"change": "published"}},
        {"eventId": "e-wd", "timestamp": 136, "data": {"change": "withdrawn"}},
    ]
    return {"resultType": "complete", "isError": False,
            "structuredContent": {"items": items, "coverage": {"from": 120, "to": 480}}}


def run(world, replay=True, late=False):
    sub = Subscription("draft.changed", "draft-D", "publisher")
    for at, msg in stream(replay):
        sub.receive(msg, at)
    records = sub.records(kind_of) + [snapshot()]
    if late:
        records += from_tool_result(audit(world), "draft-D", "publisher", kind_of, name="audit_history")
    verdicts = evaluate(SCOPE, records)
    return sub, verdicts


def naive(world, replay=True):
    """A client that reasons only from the events it received."""
    sub, _ = run(world, replay)
    return evaluate(SCOPE, sub.records(kind_of) + [snapshot()], require_coverage=False)


def hhmm(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def main():
    for replay in (True, False):
        label = "event type with replay" if replay else "event type without replay (cursor: null)"
        print(f"\n{label}")
        for world in ("quiet", "withdrawn"):
            sub, now = run(world, replay)
            _, later = run(world, replay, late=True)
            silent = naive(world, replay)["never_public"].status
            blocked = gate(now, ACTION_NEEDS)
            print(f"  {world:9}  infer from silence: {silent:9}  coverage rule: {now['never_public'].status:6}"
                  f"  action {'blocked' if blocked else 'allowed'}  after audit: {later['never_public'].status}")
        gaps = [f"{hhmm(g['span'][0]) if g['span'][0] is not None else 'unknown start'}-{hhmm(g['span'][1])} ({g['reason']})" for g in sub.gaps]
        print(f"  gap recorded by the client: {', '.join(gaps)}")


if __name__ == "__main__":
    main()
