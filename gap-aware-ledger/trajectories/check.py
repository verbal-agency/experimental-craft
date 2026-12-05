"""Check absence claims against the file at the task's base commit.

Reads claims from mine.py and task metadata from nebius/SWE-bench-extra
(repo and base_commit), fetches each claimed file once from
raw.githubusercontent.com, and records whether the name appears in the file
and whether the file defines it (def/class/assignment).

The claim is about the file as the agent saw it. Claims made after the agent
edited the file are excluded by mine.py, so the base commit is the right
reference. Files outside the repository (site-packages) cannot be checked.

Run: python3 -I trajectories/check.py claims.jsonl swe_bench_extra.parquet --out checked.jsonl
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request

import pandas as pd

DEFINE_VERBS = {"defined", "implemented", "declared", "define"}


def fetch(repo, commit, path, cache):
    key = (repo, commit, path)
    if key not in cache:
        url = f"https://raw.githubusercontent.com/{repo}/{commit}/{path}"
        req = urllib.request.Request(url, headers={"User-Agent": "trajectory-coverage-study/0.1"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    cache[key] = r.read().decode("utf-8", "replace")
                break
            except urllib.error.HTTPError as e:
                cache[key] = None if e.code == 404 else cache.get(key)
                if e.code == 404:
                    break
                time.sleep(2 ** attempt)
            except urllib.error.URLError:
                time.sleep(2 ** attempt)
    return cache.get(key)


def verdict(text, term, verb):
    name = term.split(".")[-1]
    word = re.compile(r"\b" + re.escape(name) + r"\b")
    defines = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+" + re.escape(name) + r"\b|^\s*" + re.escape(name) + r"\s*[:=]",
                         re.M)
    present = bool(word.search(text))
    defined = bool(defines.search(text))
    claim_is_definition = verb in DEFINE_VERBS
    wrong = defined if claim_is_definition else present
    lines = [n for n, line in enumerate(text.splitlines(), 1) if word.search(line)]
    return {"present": present, "defined": defined, "claim_wrong": wrong, "first_line": lines[0] if lines else None}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("claims")
    ap.add_argument("tasks")
    ap.add_argument("--out", required=True)
    ap.add_argument("--all", action="store_true", help="check every claim, not only gap claims")
    args = ap.parse_args(argv)
    tasks = pd.read_parquet(args.tasks, columns=["instance_id", "repo", "base_commit"]).set_index("instance_id")
    claims = [json.loads(l) for l in open(args.claims)]
    claims = [c for c in claims if args.all or c["gap_claim"]]
    cache, done = {}, 0
    with open(args.out, "w") as f:
        for c in claims:
            if c["instance_id"] not in tasks.index:
                c["status"] = "no task metadata"
            else:
                t = tasks.loc[c["instance_id"]]
                text = fetch(t.repo, t.base_commit, c["file"], cache)
                if text is None:
                    c["status"] = "file not found at base commit"
                else:
                    c["status"] = "checked"
                    c.update(verdict(text, c["term"], c["verb"]))
            f.write(json.dumps(c) + "\n")
            done += 1
    print(f"checked {done} claims, {len(cache)} files fetched -> {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
