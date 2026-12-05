"""Measure what agents do after a search whose results were cut off.

Works on commands and outputs, so it applies to models that expose no reasoning.
Two kinds of cut-off search:

  self-capped   the agent piped a search into `head` (or used grep -m N) and the
                output filled the cap, so more results may exist. Nothing says so.
  harness-cut   mini-SWE-agent replaced the middle of a long output with
                "<elided_chars>N characters elided</elided_chars>" and a warning.

A search is grep, rg, git grep, find or ls -R. After a cut-off search the
agent "followed up" if one of its next FOLLOW commands repeats the search
pattern without the same cap, counts matches (wc -l, grep -c, grep -l), or
narrows the path. Otherwise it "moved on" with a partial result.

Run: python3 -I trajectories/capped.py <raw dir with <model>/<instance>.json> --out capped.jsonl
"""
import argparse
import glob
import json
import os
import re
import shlex
import sys

sys.path.insert(0, os.path.dirname(__file__))
import mini_swe  # noqa: E402

FOLLOW = 6
SEARCH = re.compile(r"(?:^|[\s;&|(])(grep|rg|git\s+grep|find|ls\s+-[a-zA-Z]*R)\b")
HEAD = re.compile(r"\|\s*head(?:\s+-n)?(?:\s+-?(\d+))?\s*(?:$|[;&|)])")
GREP_M = re.compile(r"\bgrep\b[^|]*?\s-m\s*(\d+)|\bgrep\b[^|]*?--max-count[= ](\d+)")


def pairs(steps):
    """(command, output) in order. Outputs follow the turn that issued the commands."""
    out, pending = [], []
    for s in steps:
        if s["role"] == "ai":
            pending += s["commands"]
        elif s["role"] == "obs" and pending:
            out.append((pending.pop(0), s["text"]))
    return out


def body(output):
    m = re.search(r"<output>\n?(.*?)\n?</output>", output, re.S)
    return m.group(1) if m else output


def cap_of(cmd):
    """The line cap on a search, if the search's output was piped into head or limited by grep -m."""
    for seg in re.split(r"&&|;|\n", cmd):
        if not SEARCH.search(seg):
            continue
        h = HEAD.search(seg + " ")
        if h:
            return int(h.group(1) or 10)
        g = GREP_M.search(seg)
        if g:
            return int(g.group(1) or g.group(2))
    return None


def pattern_of(cmd):
    """The first quoted argument of the first search command, or the first bare argument after grep/rg."""
    seg = next((s for s in re.split(r"&&|;|\n|\|", cmd) if SEARCH.search(s)), "")
    q = re.search(r"""(['"])(.+?)\1""", seg)
    if q:
        return q.group(2)
    try:
        toks = shlex.split(seg)
    except ValueError:
        toks = seg.split()
    for i, t in enumerate(toks):
        if t in ("grep", "rg") or t.endswith("/grep"):
            rest = [x for x in toks[i + 1:] if not x.startswith("-")]
            return rest[0] if rest else None
    return None


def followed_up(pat, cap, later):
    if not pat or len(pat) < 3:
        return None
    for c in later:
        if pat not in c:
            continue
        new_cap = cap_of(c)
        if new_cap is None or (cap and new_cap > cap) or re.search(r"wc\s+-l|grep[^|]*\s-[a-zA-Z]*[cl]\b", c):
            return True
    return False


def analyse(path):
    model, iid = path.split("/")[-2], os.path.basename(path)[:-5]
    pr = pairs(mini_swe.normalize(json.load(open(path))))
    rows = []
    cmds = [c for c, _ in pr]
    for i, (cmd, out) in enumerate(pr):
        if not SEARCH.search(cmd):
            continue
        cap, text = cap_of(cmd), body(out)
        n_lines = len([l for l in text.splitlines() if l.strip()])
        harness = "<elided_chars>" in out
        self_capped = cap is not None and n_lines >= cap
        if not (self_capped or harness):
            continue
        pat = pattern_of(cmd)
        rows.append({"model": model, "instance_id": iid, "index": i, "command": cmd[:400], "kind": "harness" if harness else "self",
                     "cap": cap, "lines": n_lines, "pattern": pat,
                     "followed_up": followed_up(pat, cap, cmds[i + 1:i + 1 + FOLLOW]),
                     "last_command": i == len(pr) - 1})
    return {"model": model, "instance_id": iid, "commands": len(cmds),
            "searches": sum(bool(SEARCH.search(c)) for c in cmds),
            "capped_searches": sum(cap_of(c) is not None for c in cmds if SEARCH.search(c))}, rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("raw")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    runs = []
    with open(args.out, "w") as f:
        for p in sorted(glob.glob(os.path.join(args.raw, "*", "*.json"))):
            run, rows = analyse(p)
            runs.append(run)
            for r in rows:
                f.write(json.dumps(r) + "\n")
    with open(args.out.replace(".jsonl", "_runs.jsonl"), "w") as f:
        for r in runs:
            f.write(json.dumps(r) + "\n")
    print(f"{len(runs)} runs -> {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
