"""Track what an MCP client actually received, so a claim of absence can be checked.

The MCP Events extension (beta, protocol 2026-07-28) tells a client when it may
have missed events: `truncated: true` on a poll result or on
`notifications/events/active`, or a `{"type": "gap"}` webhook envelope. It does
not say which time window was skipped, and an event type without replay
(`cursor: null`) never reports a gap at all. The client SDK handles these
messages, and the model sees only the events that arrive.

`Subscription` keeps the covered time spans for one subscription from the
messages the client SDK already handles. `records()` turns them into the
coverage and gap records that `gap_ledger.policy.evaluate` reads. Times are
UTC epoch seconds for wire messages. Numeric fixture times retain their own units.
Use the same time scale for receipt times, occurrences, windows and tool results.
"""


from datetime import datetime


def timestamp(value):
    """Wire strings carry an offset; numeric fixtures use one consistent simulated clock."""
    if isinstance(value, str):
        iso = value[:-1] + "+00:00" if value.endswith("Z") else value
        dt = datetime.fromisoformat(iso)
        if dt.utcoffset() is None:
            raise ValueError("event timestamps must include a UTC offset")
        return dt.timestamp()
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("expected an offset timestamp or numeric time")
    return value


class Subscription:
    def __init__(self, name, subject, source):
        self.name, self.subject, self.source = name, subject, source
        self.replay = None        # unknown until the first cursor arrives
        self.spans, self.gaps, self.events = [], [], []
        self.since = self.through = None

    def _start(self, at):
        self.since = self.through = at

    def _gap(self, at, reason):
        if self.since is not None and self.through is not None and self.since < self.through:
            self.spans.append((self.since, self.through))
        self.gaps.append({"span": (self.through, at), "reason": reason})
        self._start(at)

    def _seen(self, cursor):
        if self.replay is None:
            self.replay = cursor is not None

    # Push: notifications/events/{active,event,heartbeat}. Webhook: gap envelope.
    def receive(self, message, at):
        at = timestamp(at)
        method, params = message.get("method"), message.get("params", message)
        if method == "notifications/events/active":
            first = self.through is None
            self._seen(params.get("cursor"))
            if first and not params.get("truncated"):
                self._start(at)
            elif params.get("truncated"):
                self._gap(at, "server reported truncated")
            elif not self.replay:
                self._gap(at, "reconnected to an event type without replay")
        elif method == "notifications/events/event":
            self.events.append({**params, "timestamp": timestamp(params["timestamp"])})
            self.through = at
        elif method == "notifications/events/heartbeat":
            self.through = at
        elif params.get("type") == "gap":
            self._gap(at, "webhook gap envelope")

    # Poll: the result of events/poll.
    def poll(self, result, at):
        at = timestamp(at)
        events = [{**e, "timestamp": timestamp(e["timestamp"])} for e in result.get("events", [])]
        first = self.through is None
        self._seen(result.get("cursor"))
        if result.get("truncated"):
            self._gap(at, "server reported truncated")
        elif first:
            self._start(at)
        elif not self.replay:
            self._gap(at, "polled an event type without replay")
        self.events.extend(events)
        if result.get("hasMore"):
            # A partial batch covers only up to its last event.
            stamps = [e["timestamp"] for e in events]
            self.through = max([self.through, *stamps])
        else:
            self.through = at

    def covered(self):
        current = [(self.since, self.through)] if self.through is not None and self.since < self.through else []
        return self.spans + current

    def records(self, kind_of):
        """Coverage, gap and event records in the form `policy.evaluate` reads."""
        base = {"subject": self.subject, "source": self.source}
        out = [{**base, "id": f"{self.name}/covered/{i}", "kind": "coverage", "span": list(s)}
               for i, s in enumerate(self.covered())]
        out += [{**base, "id": f"{self.name}/gap/{i}", "kind": "gap", "span": list(g["span"]),
                 "reason": g["reason"]} for i, g in enumerate(self.gaps)]
        for e in self.events:
            kind = kind_of(e)
            if kind:
                out.append({**base, "id": e["eventId"], "kind": kind, "at": e["timestamp"]})
        return out

    def gaps_in(self, window):
        """Clip uncertain intervals to a finite decision window, including unknown starts."""
        lo, hi = window
        return [(max(lo, start) if start is not None else lo, min(hi, end))
                for g in self.gaps for start, end in [g["span"]]
                if (start is None or start < hi) and end > lo]

    def describe(self, window):
        """One sentence per gap inside the window, for the model's context."""
        lo, hi = window
        return [f"No {self.name} events were received for {self.subject} from {g['span'][0] if g['span'][0] is not None else 'an unknown start'} "
                f"to {g['span'][1]} ({g['reason']}). Claims about that period are unverified."
                for g in self.gaps if (g["span"][0] is None or g["span"][0] < hi) and g["span"][1] > lo]


def from_tool_result(result, subject, source, kind_of, name="tool"):
    """Read a tools/call result that follows the coverage convention in the README.

    structuredContent = {"items": [...], "coverage": {"from": t0, "to": t1}, "nextCursor": ...}
    Coverage counts only when the server states it and no further page remains.
    """
    body = result.get("structuredContent") or {}
    base = {"subject": subject, "source": source}
    out = []
    for item in body.get("items", []):
        kind = kind_of(item)
        if kind:
            out.append({**base, "id": item["eventId"], "kind": kind, "at": timestamp(item["timestamp"])})
    cov = body.get("coverage")
    if cov and not body.get("nextCursor") and not result.get("isError"):
        out.append({**base, "id": f"{name}/coverage", "kind": "coverage", "span": [timestamp(cov["from"]), timestamp(cov["to"])]})
    return out


def gate(verdicts, required):
    """Claims an automatic action depends on that are not yet supported. Empty means proceed."""
    return [c for c in required if verdicts[c].status != "supported"]
