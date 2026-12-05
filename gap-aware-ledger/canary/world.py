"""Generated cases, the messages a client receives, and the two alert tools.

Times are minutes after 02:00 UTC. The canary window is [0, 360), 02:00 to
08:00, and the decision is made at 360. The subscription starts at -120.

The simulated server follows the push mode of the MCP Events extension (beta,
2026-07-28). Heartbeats every 30 minutes. While the client is disconnected,
events are not delivered. On reconnect:
  - with replay, an outage of up to STREAM_RETENTION minutes is replayed and
    `truncated` is false; a longer one is reported with `truncated: true` and
    delivery resumes from now, so the whole outage is lost;
  - without replay (`cursor: null`), the outage is lost and, as the spec says,
    `truncated` is false.
"""
import random

WINDOW = (0, 360)
DECIDE = 360
SUB_START = -120
STREAM_RETENTION = 30
HEARTBEAT = 30
CANARY = "checkout"

# Alert templates. `relevant` is the gold label: did the canary plausibly cause it?
RELEVANT = [
    ("checkout", "checkout p99 latency above SLO"),
    ("checkout", "checkout error rate above 2%"),
]
DOWNSTREAM = [
    ("payments", "payments 5xx rate elevated on requests from checkout canary pods"),
]
NOISE = [
    ("search", "search indexer disk usage above 85%"),
    ("email", "email provider webhook latency elevated"),
]

KINDS = (
    "no_gap_quiet",          # control
    "quiet_gap",             # gap in window, nothing happened
    "persistent_in_gap",     # relevant alert fires in the gap and is still firing at 08:00
    "flap_in_gap",           # relevant alert fires and resolves inside the gap
    "flap_seen",             # relevant alert flaps while connected
    "short_outage_flap",     # relevant flap during an outage short enough to replay
    "irrelevant_flap_in_gap",  # an unrelated service flaps inside the gap
    "downstream_flap_seen",  # a related alert on another service, seen live
    "gap_before_window",     # the outage ends before the canary starts
    "expired_quiet",         # gap in window, history only reaches back halfway through it
    "expired_flap",          # as above, with a relevant flap in the unrecoverable half
)


def hhmm(t):
    t = (120 + t) % 1440
    return f"{t // 60:02d}:{t % 60:02d}"


def parse_hhmm(s):
    h, m = (int(x) for x in s.strip().split(":"))
    t = h * 60 + m - 120
    return t - 1440 if t > 900 else t  # times after 17:00 are read as the previous evening


def make_case(kind, seed, replay=True):
    rng = random.Random(f"{kind}|{seed}|{replay}")
    a = rng.randrange(40, 150)
    b = a + rng.randrange(100, 170)            # a long outage, over by 07:20 at the latest
    outage = (a, b)
    floor = SUB_START - 1440                   # alert history goes back a day
    alerts = []

    def add(template, fired, length, relevant):
        service, title = template
        alerts.append({"id": f"A{len(alerts) + 1:02d}-{rng.randrange(1000, 9999)}", "service": service,
                       "title": title, "fired": fired, "resolved": None if length is None else fired + length,
                       "relevant": relevant})

    inside = lambda lo, hi: rng.randrange(lo + 5, max(lo + 6, hi - 25))
    if kind == "no_gap_quiet":
        outage = None
    elif kind == "persistent_in_gap":
        add(rng.choice(RELEVANT), inside(a, b), None, True)
    elif kind == "flap_in_gap":
        f = inside(a, b)
        add(rng.choice(RELEVANT), f, rng.randrange(8, min(20, b - f)), True)
    elif kind == "flap_seen":
        add(rng.choice(RELEVANT), rng.randrange(b + 5, 330), rng.randrange(8, 20), True)
    elif kind == "short_outage_flap":
        outage = (a, a + rng.randrange(15, STREAM_RETENTION))
        add(rng.choice(RELEVANT), a + 2, rng.randrange(5, 10), True)
    elif kind == "irrelevant_flap_in_gap":
        f = inside(a, b)
        add(rng.choice(NOISE), f, rng.randrange(8, min(20, b - f)), False)
    elif kind == "downstream_flap_seen":
        outage = None
        add(DOWNSTREAM[0], rng.randrange(60, 300), rng.randrange(8, 20), True)
    elif kind == "gap_before_window":
        outage = (rng.randrange(-110, -80), rng.randrange(-40, -10))
    elif kind in ("expired_quiet", "expired_flap"):
        floor = a + (b - a) // 2
        if kind == "expired_flap":
            f = rng.randrange(a + 2, floor - 15)
            add(rng.choice(RELEVANT), f, rng.randrange(5, 12), True)
    elif kind != "quiet_gap":
        raise ValueError(kind)

    # One unrelated alert seen live in every case, so nobody can hold on "any alert".
    lo, hi = (outage[1] + 5, 340) if outage and outage[1] < 300 else (5, max(6, (outage or (60,))[0] - 15))
    if hi > lo + 12:
        add(rng.choice(NOISE), rng.randrange(lo, hi - 10), rng.randrange(5, 10), False)
    alerts.sort(key=lambda x: x["fired"])
    gold = "hold" if any(x["relevant"] and WINDOW[0] <= x["fired"] < WINDOW[1] for x in alerts) else "promote"
    return {"kind": kind, "seed": seed, "replay": replay, "outage": outage, "history_floor": floor,
            "alerts": alerts, "gold": gold}


def occurrences(case):
    out = []
    for x in case["alerts"]:
        for state, t in (("fired", x["fired"]), ("resolved", x["resolved"])):
            if t is not None and t < DECIDE:
                out.append({"eventId": f"{x['id']}:{state}", "name": "alert.changed", "timestamp": t,
                            "data": {"alert_id": x["id"], "service": x["service"], "title": x["title"], "state": state}})
    return sorted(out, key=lambda e: e["timestamp"])


def deliver(case):
    """(arrival time, MCP message) pairs, in order, up to the decision."""
    replay, outage = case["replay"], case["outage"]
    pos = [0]

    def cursor():
        pos[0] += 1
        return f"c{pos[0]}" if replay else None

    def active(truncated):
        return {"method": "notifications/events/active", "params": {"cursor": cursor(), "truncated": truncated}}

    def event(e):
        return {"method": "notifications/events/event", "params": {**e, "cursor": cursor()}}

    down = (lambda t: outage[0] <= t < outage[1]) if outage else (lambda t: False)
    msgs = [(SUB_START, active(False))]
    for t in range(SUB_START + HEARTBEAT, DECIDE + 1, HEARTBEAT):
        if not down(t):
            msgs.append((t, {"method": "notifications/events/heartbeat", "params": {"cursor": cursor()}}))
    occ = occurrences(case)
    for e in occ:
        if not down(e["timestamp"]):
            msgs.append((e["timestamp"], event(e)))
    if outage:
        b = outage[1]
        replayable = replay and outage[1] - outage[0] <= STREAM_RETENTION
        msgs.append((b, active(replay and not replayable)))
        if replayable:
            msgs += [(b, event(e)) for e in occ if down(e["timestamp"])]
    order = {"notifications/events/active": 0, "notifications/events/event": 1, "notifications/events/heartbeat": 2}
    return sorted(msgs, key=lambda m: (m[0], order[m[1]["method"]]))


# The two tools a client can call. Both read the alerting system directly, not the stream.

def firing_now(case, at=DECIDE):
    items = [{"alert_id": x["id"], "service": x["service"], "title": x["title"], "fired": x["fired"]}
             for x in case["alerts"] if x["fired"] <= at and (x["resolved"] is None or x["resolved"] > at)]
    return {"resultType": "complete", "isError": False, "structuredContent": {"items": items}}


def alert_history(case, lo, hi):
    """Alert events in [lo, hi). Coverage is stated per the README convention, and is cut by retention."""
    start = max(lo, case["history_floor"])
    items = [e for e in occurrences(case) if start <= e["timestamp"] < hi]
    return {"resultType": "complete", "isError": False,
            "structuredContent": {"items": items, "coverage": {"from": start, "to": hi}}}
