"""Can a webhook subscriber lose events without any signal? A simulation of the MCP Events webhook mode.

The question comes from reading the Events extension spec (beta, protocol
2026-07-28), "Webhook event delivery":

  - the server retries each failed delivery a bounded number of times (the spec
    suggests 3 to 5 attempts over at most 10 to 15 minutes), then abandons it;
  - the cursor in each payload and refresh response is a watermark: every event
    at or before it has been "acknowledged by the endpoint or abandoned by the
    server", and the client persists the most recent one;
  - a gap (`truncated: true`, or a `{"type": "gap"}` envelope) is defined for a
    server that resumes later than the client's cursor, and for throttling that
    skips events. Running out of retries is not listed;
  - on a refresh of a live subscription, a cursor at or behind the in-flight
    position is a no-op;
  - `deliveryStatus` is optional and has no count of abandoned events. The
    example suspension threshold needs over 95% failure across 60 minutes and
    at least 100 attempts.

This module implements those rules literally, runs an endpoint outage, and
feeds what the client receives into the same coverage tracker and canary
decision (design E) as the stream experiment. Variants:

  spec              the rules above
  status            as spec, and the server includes deliveryStatus on refresh
  client-replay     status, plus a client workaround: on lastError, unsubscribe and
                    resubscribe from a cursor received before failedSince
  report-abandoned  proposed change: a refresh reports abandoned events as a gap
                    (truncated: true, cursor from before the first abandoned event)
  hold-watermark    proposed change: the watermark never passes an abandoned event
                    while the subscription is live, and a refresh re-queues them

Times are minutes after 02:00 UTC, as in world.py.

Run: python3 -B -m canary.webhook
"""
from dataclasses import dataclass, field

from gap_ledger.mcp import Subscription

from .world import CANARY, DECIDE, WINDOW, hhmm

RETRIES = (0, 1, 4, 10)        # attempt offsets in minutes: 4 attempts within 10 minutes
REFRESH_EVERY = 30
VARIANTS = ("spec", "status", "client-replay", "report-abandoned", "hold-watermark")


@dataclass
class Event:
    pos: int
    at: int
    alert: str
    service: str
    title: str
    state: str

    def occurrence(self, cursor):
        return {"eventId": f"{self.alert}:{self.state}", "name": "alert.changed", "timestamp": self.at,
                "data": {"alert_id": self.alert, "service": self.service, "title": self.title, "state": self.state},
                "cursor": cursor}


def cur(pos):
    return f"p{pos}"


def pos_of(cursor):
    return int(cursor[1:])


@dataclass
class Server:
    log: list                  # durable upstream, in position order
    down: tuple                # endpoint outage [start, end)
    variant: str = "spec"
    acked: set = field(default_factory=set)
    abandoned: set = field(default_factory=set)
    abandoned_unreported: list = field(default_factory=list)
    queue: list = field(default_factory=list)   # (time, pos, attempt)
    errors_since_refresh: list = field(default_factory=list)
    last_ok: int = None

    def watermark(self):
        done = self.acked | (set() if self.variant == "hold-watermark" else self.abandoned)
        w = -1
        for e in self.log:
            if e.pos in done:
                w = e.pos
            else:
                break
        return w

    def endpoint_up(self, t):
        return not (self.down[0] <= t < self.down[1])

    def run_until(self, t_end, deliver):
        """Process upstream emissions and retries up to t_end. `deliver(time, body)` is the endpoint."""
        for e in self.log:
            if e.at < t_end and not any(q[1] == e.pos for q in self.queue) and e.pos not in self.acked | self.abandoned \
                    and not getattr(e, "_queued", False):
                e._queued = True
                self.queue.append((e.at, e.pos, 0))
        self.queue.sort()
        while self.queue and self.queue[0][0] < t_end:
            t, p, attempt = self.queue.pop(0)
            e = self.log[p]
            if self.endpoint_up(t):
                self.acked.add(p)
                self.last_ok = t
                deliver(t, e.occurrence(cur(self.watermark())))
            else:
                self.errors_since_refresh.append(t)
                if attempt + 1 < len(RETRIES):
                    self.queue.append((e.at + RETRIES[attempt + 1], p, attempt + 1))
                    self.queue.sort()
                else:
                    self.abandoned.add(p)
                    self.abandoned_unreported.append(p)

    def refresh(self, t, client_cursor):
        """events/subscribe on a live subscription."""
        resp = {"resultType": "complete", "cursor": cur(self.watermark()), "truncated": False}
        if self.variant in ("status", "client-replay") and self.errors_since_refresh:
            resp["deliveryStatus"] = {"active": True, "lastError": "http_5xx", "failedSince": min(self.errors_since_refresh),
                                      "lastDeliveryAt": self.last_ok}
        if self.variant == "report-abandoned" and self.abandoned_unreported:
            first = min(self.abandoned_unreported)
            resp.update({"truncated": True, "cursor": cur(first - 1)})
            self.abandoned_unreported = []
        if self.variant == "hold-watermark":
            for p in sorted(self.abandoned):
                self.abandoned.discard(p)
                self.queue.append((t, p, 0))
            self.queue.sort()
        self.errors_since_refresh = []
        return resp

    def resubscribe(self, t, cursor):
        """events/unsubscribe then events/subscribe with an older cursor: a new subscription replays from it."""
        start = pos_of(cursor) + 1
        for e in self.log:
            if e.pos >= start and e.at < t:
                self.acked.discard(e.pos)
                self.abandoned.discard(e.pos)
                self.queue.append((t, e.pos, 0))
        self.queue.sort()
        return {"resultType": "complete", "cursor": cursor, "truncated": False}


def scenario(kind="flap_in_outage"):
    """An endpoint outage from 03:05 to 03:45. A checkout alert flaps inside it, or nothing happens."""
    events = [("A01", "search", "search indexer disk usage above 85%", 20, 26)]
    if kind == "flap_in_outage":
        events.append(("A02", CANARY, "checkout error rate above 2%", 72, 80))
    if kind == "flap_resolves_after":
        events.append(("A02", CANARY, "checkout error rate above 2%", 72, 98))
    events.append(("A03", "email", "email provider webhook latency elevated", 200, 207))
    flat = sorted([(f, a, s, ti, "fired") for a, s, ti, f, r in events] + [(r, a, s, ti, "resolved") for a, s, ti, f, r in events])
    log = [Event(i, t, a, s, ti, st) for i, (t, a, s, ti, st) in enumerate(flat)]
    gold = "hold" if kind != "quiet_outage" else "promote"
    return log, (65, 105), gold


def run(variant, kind="flap_in_outage"):
    log, down, gold = scenario(kind)
    server = Server(log, down, variant)
    sub = Subscription("alert.changed", "platform-alerts", "alerting")
    sub.receive({"method": "notifications/events/active", "params": {"cursor": cur(-1), "truncated": False}}, WINDOW[0] - 5)
    persisted = [(WINDOW[0] - 5, cur(-1))]     # (time received, cursor)
    received = []

    def deliver(t, occ):
        received.append(occ["eventId"])
        sub.receive({"method": "notifications/events/event", "params": occ}, t)
        persisted.append((t, occ["cursor"]))

    actions = []
    for t in range(WINDOW[0], DECIDE + 1, REFRESH_EVERY):
        server.run_until(t, deliver)
        resp = server.refresh(t, persisted[-1][1])
        if resp.get("truncated"):
            actions.append(f"{hhmm(t)} refresh reported truncated")
            sub.receive({"method": "notifications/events/active", "params": {"cursor": resp["cursor"], "truncated": True}}, t)
            replay = server.resubscribe(t, resp["cursor"])
            persisted.append((t, replay["cursor"]))
        else:
            # A refresh on a live subscription counts as liveness: the watermark covers up to now.
            sub.receive({"method": "notifications/events/heartbeat", "params": {"cursor": resp["cursor"]}}, t)
            persisted.append((t, resp["cursor"]))
        status = resp.get("deliveryStatus")
        if status:
            actions.append(f"{hhmm(t)} refresh deliveryStatus lastError={status['lastError']}")
            if variant == "client-replay":
                older = [c for (rt, c) in persisted if rt < status["failedSince"]]
                server.resubscribe(t, older[-1])
                actions.append(f"{hhmm(t)} client resubscribed from {older[-1]}")
    server.run_until(DECIDE + 1, deliver)

    from .designs import fired_in_window, rule_relevant
    seen = [e for e in fired_in_window(sub.events) if rule_relevant(e)]
    gaps_in_window = [g for g in sub.gaps if g["span"][0] < WINDOW[1] and g["span"][1] > WINDOW[0]]
    if seen:
        action = "hold"
    elif gaps_in_window:
        action = "hold"   # design E would backfill here; a reported gap is enough to stop the promotion
    else:
        action = "promote"
    lost = sorted({f"{e.alert}:{e.state}" for e in log} - set(received))
    return {"variant": variant, "kind": kind, "gold": gold, "action": action, "lost": lost,
            "gap_signaled": bool(gaps_in_window), "abandoned": sorted(server.abandoned), "notes": actions,
            "orphan_resolved": sorted({r.split(":")[0] for r in received if r.endswith(":resolved")}
                                      - {r.split(":")[0] for r in received if r.endswith(":fired")})}


def sweep(lengths=(2, 5, 8, 10, 11, 15, 30, 60)):
    """Events every two minutes; how many are lost silently for each outage length, under the spec rules?"""
    out = {}
    for n in lengths:
        log = [Event(i, 60 + 2 * i, f"N{i:02d}", "search", "noise", "fired") for i in range(60)]
        server = Server(log, (100, 100 + n), "spec")
        got = set()
        server.run_until(DECIDE + 60, lambda t, occ: got.add(occ["eventId"]))
        out[n] = (len(log) - len(got), server.watermark() == len(log) - 1)
    return out


def main():
    print("Outage length vs events lost (one event every 2 minutes, spec rules):")
    for n, (lost, passed) in sweep().items():
        print(f"  {n:>3} min down: {lost:>2} lost, watermark advanced past them: {'yes' if passed and lost else '-'}")
    print()
    kinds = ("flap_in_outage", "flap_resolves_after", "quiet_outage")
    print("Endpoint down 03:05-03:45. Retries at +0, +1, +4, +10 minutes, then abandoned. Refresh every 30 minutes.\n")
    print(f"{'variant':18} {'case':20} {'lost events':34} {'gap signal':10} {'decision':9} note")
    for v in VARIANTS:
        for k in kinds:
            r = run(v, k)
            wrong = r["action"] == "promote" and r["gold"] == "hold"
            note = "BAD PROMOTION" if wrong else ("held a clean build" if r["action"] != r["gold"] else "")
            if r["orphan_resolved"]:
                note += f" (received 'resolved' for {', '.join(r['orphan_resolved'])} without 'fired')"
            print(f"{v:18} {k:20} {', '.join(r['lost']) or '-':34} {'yes' if r['gap_signaled'] else 'no':10} "
                  f"{r['action']:9} {note}")


if __name__ == "__main__":
    main()
