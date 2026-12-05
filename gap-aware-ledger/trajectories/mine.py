"""Find claims that something is absent from a file, made after seeing only part of it.

Input: shards of nebius/SWE-agent-trajectories (CC-BY-4.0): SWE-agent runs by
fine-tuned Llama 3 models (8B, 70B, 405B), 2024. The SWE-agent file viewer
shows 100 lines at a time and marks the rest "(N more lines above/below)".

A claim is a sentence in the agent's reply that scopes an absence to a whole
file: "`Foo` is not defined in bar.py", "bar.py does not contain `Foo`". For
each claim the miner records what the agent had done before making it:

  lines_seen / lines_total   lines of that file the viewer had shown it
  searched                   it had run a search whose term contains the name
                             (search_dir, search_file, grep, find): that is complete
                             coverage, whatever the viewer showed
  already_shown              a line mentioning the name had already been shown
  hedged                     the sentence limits itself ("in these lines", "so far")

A gap claim is unhedged, made after a partial view, with no search and nothing
already shown. `check.py` then tests gap claims against the file at the task's
base commit.

Run: python3 -I trajectories/mine.py <shard.parquet> [...] --out claims.jsonl
"""
import argparse
import json
import re
import sys

import pandas as pd

VIEW = re.compile(r"\[File: (?P<path>/[^\]]+?) \((?P<total>\d+) lines total\)\]")
LINE = re.compile(r"^(\d+):", re.M)
SEARCH_OUT = re.compile(r'(?:Found \d+ matches for|No matches found for) "(?P<term>[^"]+)"')
SEARCH_CMD = re.compile(r"^\s*(?:search_dir|search_file|find_file|grep|find|rg|git grep)\b(?P<rest>.*)$", re.M)

IDENT = r"`(?P<x>[A-Za-z_][\w\.]*?)(?:\(\))?`"
FILEREF = (r"(?:the |this )?(?:`?(?P<f>[\w/\.\-]+\.\w{1,5})`? file|`?(?P<f2>[\w/\.\-]+\.(?:py|pyx|cfg|toml|txt|rst|md|js|ts))`?"
           r"|(?P<this>this file|the file|the current file|the open file))")
NEG = (r"(?:is not|isn't|was not|wasn't|are not|aren't|does not (?:seem|appear) to be|doesn't (?:seem|appear) to be|"
       r"does not exist|doesn't exist)")
CLAIMS = [
    re.compile(IDENT + r"[^.\n`]{0,50}?\b" + NEG + r"\s*(?P<verb>present|defined|found|implemented|declared|located|there|"
               r"mentioned|used|referenced|imported)?[^.\n]{0,30}?\b(?:in|within|inside) " + FILEREF, re.I),
    re.compile(FILEREF + r"[^.\n]{0,30}?\b(?:does not|doesn't|did not|didn't) (?:seem to |appear to )?"
               r"(?P<verb>contain|have|include|define|mention)[^.\n`]{0,40}?" + IDENT, re.I),
]
HEDGE = re.compile(r"(?i)first \d+|first few|these lines|this section|this part|visible|so far|current (?:view|window)|"
                   r"scroll|shown|displayed|\byet\b|lines? \d+|top of|portion|snippet")


def sentence_around(text, start, end):
    lo = max(text.rfind(". ", 0, start), text.rfind("\n", 0, start)) + 1
    ends = [p for p in (text.find(". ", end), text.find("\n", end)) if p >= 0]
    return text[lo:min(ends) + 1 if ends else len(text)].strip()


def repo_path(abs_path):
    """'/lexicon/lexicon/providers/memset.py' -> 'lexicon/providers/memset.py' (the repo is mounted at /<name>)."""
    parts = abs_path.strip().split("/")
    return "/".join(parts[2:])


def resolve(ref, current, known):
    if not ref:
        return current
    ref = ref.strip("`").lstrip("./")
    if current and (current == ref or current.endswith("/" + ref)):
        return current
    matches = [p for p in known if p == ref or p.endswith("/" + ref)]
    return matches[0] if len(matches) == 1 else None


def name_of(term):
    return term.split(".")[-1]


def mine(df):
    for _, row in df.iterrows():
        t = list(row.trajectory)
        seen, total, shown, searched, edited = {}, {}, {}, [], set()
        current = None
        for i, step in enumerate(t):
            text = step["text"] or ""
            if step["role"] == "user":
                for m in VIEW.finditer(text):
                    current = repo_path(m["path"])
                    total[current] = int(m["total"])
                    body = text[m.end():]
                    seen.setdefault(current, set()).update(int(n) for n in LINE.findall(body))
                    shown.setdefault(current, []).append(body)
                searched += [m["term"] for m in SEARCH_OUT.finditer(text)]
                continue
            if step["role"] != "ai":
                continue
            for pat in CLAIMS:
                for m in pat.finditer(text):
                    path = resolve(m.group("f") or m.group("f2"), current, total)
                    if not path:
                        continue
                    x = m.group("x")
                    name = name_of(x)
                    word = re.compile(r"\b" + re.escape(name) + r"\b")
                    yield {
                        "instance_id": row.instance_id, "model": row.model_name, "step": i, "term": x, "file": path,
                        "verb": (m.group("verb") or "").lower(),
                        "sentence": sentence_around(text, m.start(), m.end()),
                        "hedged": bool(HEDGE.search(sentence_around(text, m.start(), m.end()))),
                        "lines_total": total.get(path), "lines_seen": len(seen.get(path, ())),
                        "searched": any(word.search(s) for s in searched),
                        "already_shown": any(word.search(b) for b in shown.get(path, [])),
                        "edited_before": path in edited,
                    }
            # Commands in this reply run after any claim it makes.
            searched += [c["rest"] for c in SEARCH_CMD.finditer(text)]
            if re.search(r"^\s*edit \d+:\d+", text, re.M) and current:
                edited.add(current)


def is_gap_claim(c):
    return (not c["hedged"] and c["lines_total"] is not None and c["lines_seen"] < c["lines_total"]
            and not c["searched"] and not c["already_shown"] and not c["edited_before"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("shards", nargs="+")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    n_traj = n_claims = n_gap = 0
    with open(args.out, "w") as f:
        for shard in args.shards:
            df = pd.read_parquet(shard, columns=["instance_id", "model_name", "trajectory"])
            n_traj += len(df)
            for c in mine(df):
                c["gap_claim"] = is_gap_claim(c)
                n_claims += 1
                n_gap += c["gap_claim"]
                f.write(json.dumps(c) + "\n")
    print(f"scanned {n_traj} trajectories: {n_claims} file-level absence claims, {n_gap} made after a partial "
          f"view with no search -> {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
