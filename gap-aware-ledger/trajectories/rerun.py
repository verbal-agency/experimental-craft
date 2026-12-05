"""Re-run each self-capped search without its cap, on the repository at the task's base commit.

For every search the agent piped into `head` (and that filled the cap), this
removes the capping `head`, runs the rest in a checkout of the task's base
commit, and records what the cap hid: how many lines, which files, and whether
any hidden file is one the reference fix (SWE-bench Verified gold patch) edits.
It also records whether the agent opened that file anyway later in the run.

What counts as visible comes from the output the agent actually received, read
from its recorded trajectory (--runs-dir, required). A fresh search can return
matches in a different order, so the first N lines of the re-run are not a safe
stand-in for what the agent saw. A file is hidden if the uncapped re-run matched
it and the agent's recorded output did not show it.

Only plain search pipelines are executed: every stage must be cd, grep, egrep,
find (without -exec, -delete, -ok or -fprint), xargs grep/wc, sort, uniq, wc,
cut, cat or head/tail. No redirection, command substitution or other programs.
Anything else is skipped and counted. The agent ran in the task's Docker image
after its own edits, so a re-run on the base commit is an approximation.

Run: python3 -I trajectories/rerun.py capped.jsonl swe_bench_verified.parquet <work dir> --runs-dir <raw trajectories> --out rerun.jsonl
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from capped import HEAD, SEARCH  # noqa: E402

ALLOWED = {"cd", "grep", "egrep", "fgrep", "find", "xargs", "sort", "uniq", "wc", "cut", "cat", "head", "tail", "ls"}
FIND_BAD = re.compile(r"-(exec|execdir|delete|ok|okdir|fprint|fprintf|fls)\b")
PATH = re.compile(r"(?:^|\s|\./|/testbed/)((?:[\w\-.]+/)*[\w\-.]+\.(?:py|pyx|pyi|cfg|txt|rst|toml|js|c|h))\b")


def gold_files(patch):
    return set(re.findall(r"^diff --git a/(\S+) b/", patch, re.M))


def checkout(work, repo, commit):
    """A checkout of repo@commit under work/, fetched shallowly and reused."""
    base = os.path.join(work, "repos", repo.replace("/", "__"))
    tree = os.path.join(work, "trees", repo.replace("/", "__") + "@" + commit[:12])
    if os.path.isdir(tree):
        return tree
    if not os.path.isdir(base):
        subprocess.run(["git", "init", "-q", base], check=True)
        subprocess.run(["git", "-C", base, "remote", "add", "origin", f"https://github.com/{repo}"], check=True)
    subprocess.run(["git", "-C", base, "fetch", "-q", "--depth", "1", "origin", commit], check=True, timeout=900)
    subprocess.run(["git", "-C", base, "worktree", "add", "-q", "--detach", tree, commit], check=True)
    return tree


def tokens(cmd):
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    return list(lex)


def replay_stages(cmd):
    """Remove the head stage that capped a search. Returns None if the command is not safe to run.

    Parsing is quote-aware, so a `|` inside a grep pattern is not a pipe.
    """
    if "`" in cmd or "$(" in cmd:
        return None
    try:
        toks = tokens(cmd.replace("\n", " ; "))
    except ValueError:
        return None
    segments, cur = [], [[]]
    for t in toks:
        if t in ("&&", ";"):
            segments.append(cur)
            cur = [[]]
        elif t == "|":
            cur.append([])
        elif t and set(t) <= set("|&;<>()"):
            return None  # ||, &, redirection, subshell
        else:
            cur[-1].append(t)
    segments.append(cur)
    kept = []
    for stages in segments:
        stages = [s for s in stages if s]
        if not stages:
            continue
        if any(SEARCH.search(" ".join(s)) for s in stages):
            for j in range(len(stages) - 1, 0, -1):
                if stages[j][0] == "head":
                    stages = stages[:j] + stages[j + 1:]
                    break
        for st in stages:
            if st[0] not in ALLOWED:
                return None
            if st[0] == "find" and any(FIND_BAD.fullmatch(t) for t in st):
                return None
            if st[0] == "xargs":
                prog = next((t for t in st[1:] if not t.startswith("-")), "")
                if prog not in ("grep", "egrep", "wc"):
                    return None
        kept.append(stages)
    return kept or None


def strip_cap(cmd):
    stages = replay_stages(cmd)
    return " && ".join(" | ".join(map(shlex.join, pipeline)) for pipeline in stages) if stages else None


def run(stages, tree, timeout=60):
    """Check each pipeline stage; grep exit 1 means no match, even before a successful wc."""
    if not stages:
        return "unsupported", []
    script = []
    for pipeline in stages:
        pipeline = [[arg.replace("/testbed", os.fspath(tree)) for arg in argv] for argv in pipeline]
        script.append(" | ".join(map(shlex.join, pipeline)))
        script.append('rc=("${PIPESTATUS[@]}")')
        for i, argv in enumerate(pipeline):
            allowed = "1" if argv[0] in ("grep", "egrep", "fgrep") else "0"
            script.append(f'(( rc[{i}] <= {allowed} )) || exit 2')
        # Preserve the existing && semantics between commands. An empty upstream
        # grep feeding a successful count is still a successful measurement.
        script.append(f'(( rc[{len(pipeline) - 1}] == 0 )) || exit 1')
    try:
        p = subprocess.run(["bash", "-c", "\n".join(script)], cwd=tree, capture_output=True,
                           text=True, timeout=timeout, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    except subprocess.TimeoutExpired:
        return "timeout", []
    except (OSError, UnicodeError):
        return "execution_error", []
    if p.returncode not in (0, 1):
        return "execution_error", []
    if p.returncode == 1:
        return "no_matches", []
    lines = [line for line in p.stdout.splitlines() if line.strip()]
    return ("ok" if lines else "no_matches"), lines


def files_in(lines, tree):
    out = set()
    for l in lines:
        for m in PATH.finditer(l.replace(tree + "/", "")):
            out.add(m.group(1).lstrip("./"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("capped")
    ap.add_argument("verified")
    ap.add_argument("work")
    ap.add_argument("--out", required=True)
    ap.add_argument("--runs-dir", required=True, help="raw trajectories: what the agent saw, and what it opened later")
    args = ap.parse_args(argv)
    tasks = pd.read_parquet(args.verified, columns=["instance_id", "repo", "base_commit", "patch"]).set_index("instance_id")
    rows = [json.loads(l) for l in open(args.capped)]
    rows = [r for r in rows if r["kind"] == "self"]
    import mini_swe
    from capped import body, pairs
    traces = {}
    for r in rows:
        k = (r["model"], r["instance_id"])
        if k not in traces:
            p = os.path.join(args.runs_dir, r["model"], r["instance_id"] + ".json")
            traces[k] = pairs(mini_swe.normalize(json.load(open(p))))
    skipped = 0
    with open(args.out, "w") as f:
        for r in rows:
            t = tasks.loc[r["instance_id"]]
            safe = replay_stages(r["command"])
            if not safe:
                skipped += 1
                r["rerun"] = "unsupported"
                f.write(json.dumps(r) + "\n")
                continue
            tree = checkout(args.work, t.repo, t.base_commit)
            r["rerun"], lines = run(safe, tree)
            if r["rerun"] in ("ok", "no_matches"):
                gold = gold_files(t.patch)
                trace = traces[(r["model"], r["instance_id"])]
                cmd, received = trace[r["index"]]
                if cmd[:200] != r["command"][:200]:
                    raise ValueError(f"trace index mismatch for {r['model']} {r['instance_id']} {r['index']}")
                visible = files_in(body(received).splitlines(), "/testbed")
                hidden = lines[r["cap"]:]
                hidden_files = files_in(lines, tree) - visible
                cmds = [c for c, _ in trace]
                later = " ".join(cmds[r["index"] + 1:])
                before = " ".join(cmds[:r["index"]])
                hit = sorted(g for g in gold if g in hidden_files)
                named = lambda g, text: g in text or os.path.basename(g) in text
                r.update({"total_lines": len(lines), "hidden_lines": len(hidden),
                          "hidden_files": len(hidden_files), "gold_hidden": hit,
                          "gold_visible": sorted(g for g in gold if g in visible),
                          "gold_hidden_opened_later": {g: named(g, later) for g in hit},
                          "gold_hidden_seen_before": {g: named(g, before) for g in hit}})
            f.write(json.dumps(r) + "\n")
    print(f"{len(rows)} self-capped searches, {skipped} skipped as unsafe -> {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
