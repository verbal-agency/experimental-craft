"""Run the five deterministic client designs over generated cases. No model, no network.

  python3 -B -m canary.compare            # per-kind table, 50 seeds per kind and stream type
  python3 -B -m canary.compare --json     # machine-readable totals
"""
import argparse
import json
from collections import defaultdict

from .designs import DESIGNS, decide, score
from .world import KINDS, make_case


def run(seeds=50):
    rows = []
    for kind in KINDS:
        for replay in (True, False):
            for seed in range(seeds):
                case = make_case(kind, seed, replay)
                for d in DESIGNS:
                    out = decide(d, case)
                    rows.append({"design": d, "kind": kind, "replay": replay, "seed": seed, "gold": case["gold"],
                                 "action": out["action"], "calls": len(out["calls"]), **score(case, out["action"])})
    return rows


def summarize(rows, by):
    agg = defaultdict(lambda: defaultdict(int))
    for r in rows:
        a = agg[tuple(r[k] for k in by)]
        a["n"] += 1
        for k in ("bad_promotion", "needless_hold", "escalated", "calls"):
            a[k] += r[k]
    return agg


def cell(a):
    n = a["n"]
    if a["bad_promotion"]:
        label = "BAD" if a["bad_promotion"] == n else f"{a['bad_promotion']}/{n} bad"
    elif a["escalated"]:
        label = "escalate" if a["escalated"] == n else f"{a['escalated']}/{n} escalate"
    elif a["needless_hold"]:
        label = "needless" if a["needless_hold"] == n else f"{a['needless_hold']}/{n} needless"
    else:
        label = "ok"
    calls = a["calls"] / n
    return label + (f" +{calls:g}" if calls else "")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", type=int, default=50)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    rows = run(args.seeds)
    per = summarize(rows, ("kind", "replay", "design"))
    if args.json:
        print(json.dumps([{"kind": k, "replay": r, "design": d, **v} for (k, r, d), v in per.items()], indent=1))
        return
    mixed = sum(1 for v in per.values() if 0 < v["bad_promotion"] + v["needless_hold"] + v["escalated"] < v["n"])
    print(f"{args.seeds} generated timings per row. BAD = promoted although a relevant alert fired. "
          "needless = held a good build. escalate = handed to a person. +n = tool calls per decision.")
    print(f"Rows where the outcome depended on timing: {mixed}.\n")
    print(f"{'case':24} {'stream':9} " + " ".join(f"{d:>13}" for d in DESIGNS))
    for kind in KINDS:
        for replay in (True, False):
            print(f"{kind:24} {'replay' if replay else 'no replay':9} "
                  + " ".join(f"{cell(per[(kind, replay, d)]):>13}" for d in DESIGNS))


if __name__ == "__main__":
    main()
