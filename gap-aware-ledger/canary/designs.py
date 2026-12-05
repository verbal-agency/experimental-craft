"""Five deterministic ways to write the client, and how each decides at 08:00.

Every design reads the same delivered messages and holds if it has seen a
relevant alert fire in the window. Relevance here is a fixed rule (the alert is
on the canary's own service), because a deterministic client has nothing else.
The designs differ only in what they do about a possible gap.

  A ignore     persist the cursor and carry on (the spec's minimum)
  B state      on `truncated`, re-read current alert state (the spec's suggestion)
  C state+     as B, and also on any reconnect to a stream without replay
  D block      hold after any detected gap, anywhere
  E scoped     find gaps inside the window, read alert history for exactly those
               spans, and escalate to a person if history cannot cover them
"""
from gap_ledger.mcp import Subscription

from .world import CANARY, WINDOW, alert_history, deliver, firing_now

DESIGNS = ("A", "B", "C", "D", "E")
TRUNCATED = "server reported truncated"


def rule_relevant(item):
    return item.get("service", item.get("data", {}).get("service")) == CANARY


def receive(case):
    sub = Subscription("alert.changed", "platform-alerts", "alerting")
    for at, msg in deliver(case):
        sub.receive(msg, at)
    return sub


def fired_in_window(events):
    return [e for e in events if e["data"]["state"] == "fired" and WINDOW[0] <= e["timestamp"] < WINDOW[1]]


def window_gaps(sub):
    lo, hi = WINDOW
    return [(max(g["span"][0], lo), min(g["span"][1], hi)) for g in sub.gaps
            if g["span"][0] < hi and g["span"][1] > lo]


def decide(design, case):
    sub = receive(case)
    calls = []
    seen = [e for e in fired_in_window(sub.events) if rule_relevant(e)]
    if seen:
        return {"action": "hold", "calls": calls, "reason": f"saw {seen[0]['data']['title']}"}
    truncated = any(g["reason"] == TRUNCATED for g in sub.gaps)
    any_gap = bool(sub.gaps)

    if design in ("B", "C") and (truncated if design == "B" else any_gap):
        calls.append("firing_now")
        now = [x for x in firing_now(case)["structuredContent"]["items"] if rule_relevant(x)]
        if now:
            return {"action": "hold", "calls": calls, "reason": f"firing now: {now[0]['title']}"}
    if design == "D" and any_gap:
        return {"action": "hold", "calls": calls, "reason": "a gap was detected"}
    if design == "E":
        for lo, hi in window_gaps(sub):
            calls.append("alert_history")
            body = alert_history(case, lo, hi)["structuredContent"]
            found = [e for e in fired_in_window(body["items"]) if rule_relevant(e)]
            if found:
                return {"action": "hold", "calls": calls, "reason": f"backfilled {found[0]['data']['title']}"}
            if body["coverage"]["from"] > lo:
                return {"action": "escalate", "calls": calls, "reason": "history no longer covers part of the gap"}
    return {"action": "promote", "calls": calls, "reason": "no relevant alert seen"}


def score(case, action):
    bad = action == "promote" and case["gold"] == "hold"
    needless = action in ("hold", "escalate") and case["gold"] == "promote"
    return {"correct": action == case["gold"] or (action == "escalate" and case["gold"] == "hold"),
            "bad_promotion": bad, "needless_hold": needless, "escalated": action == "escalate"}
