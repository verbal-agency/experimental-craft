"""Read (command, output) pairs from several SWE-bench harnesses, and measure search capping per harness.

Formats handled:
  mini-v2      mini-SWE-agent 2.x: tool calls (see mini_swe.normalize)
  text         mini-SWE-agent 1.x and live-SWE-agent: one ```bash block per assistant message,
               the observation in the next user message
  sonar        Sonar Foundation Agent: llama-index messages, `bash` tool calls in additional_kwargs
  openhands    OpenHands (GPT-5 run): `execute_bash` tool calls, tool messages after
OpenHands' Claude Opus 4.5 run logs actions as "Action: unknown", so its commands can't be read.

Run: python3 -I trajectories/harnesses.py <raw dir with <submission>/<instance>.json> --out harness_capping.json
"""
import argparse
import ast
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
import mini_swe  # noqa: E402
from capped import SEARCH, body, cap_of, followed_up, pattern_of  # noqa: E402

BASH_BLOCK = re.compile(r"```(?:bash|sh)?\s*\n(.*?)```", re.S)


def _lit(v):
    if isinstance(v, str) and v[:1] in "[{":
        try:
            return ast.literal_eval(v)
        except (ValueError, SyntaxError):
            try:
                return json.loads(v)
            except ValueError:
                return v
    return v


def _text(v):
    v = _lit(v)
    if isinstance(v, list):
        return "\n".join(str(x.get("text") or x.get("content") or "") if isinstance(x, dict) else str(x) for x in v)
    return v if isinstance(v, str) else json.dumps(v)


def detect(traj):
    if isinstance(traj, dict) and "messages" in traj:
        roles = {m.get("role") for m in traj["messages"] if isinstance(m, dict)}
        if "tool" in roles or any(m.get("object") == "response" for m in traj["messages"]):
            return "mini-v2"
        return "text"
    if isinstance(traj, list) and traj and isinstance(traj[0], dict):
        if "blocks" in traj[0] or "additional_kwargs" in traj[0]:
            return "sonar"
        return "openhands"
    return "unknown"


def pairs(traj):
    fmt = detect(traj)
    out = []
    if fmt == "mini-v2":
        from capped import pairs as p2
        return fmt, p2(mini_swe.normalize(traj))
    if fmt == "text":
        pending = None
        for m in traj["messages"]:
            c = m.get("content") if isinstance(m.get("content"), str) else _text(m.get("content"))
            if m.get("role") == "assistant":
                b = BASH_BLOCK.findall(c or "")
                pending = b[0].strip() if b else None
            elif m.get("role") == "user" and pending is not None:
                out.append((pending, c or ""))
                pending = None
        return fmt, out
    if fmt == "sonar":
        pending = {}
        for m in traj:
            kw = _lit(m.get("additional_kwargs")) or {}
            if m.get("role") == "assistant" and isinstance(kw, dict):
                for tc in kw.get("tool_calls", []) or []:
                    if tc.get("function", {}).get("name") == "bash":
                        args = _lit(tc["function"].get("arguments")) or {}
                        pending[tc.get("id")] = args.get("command", "") if isinstance(args, dict) else str(args)
            elif m.get("role") == "tool" and isinstance(kw, dict) and kw.get("tool_call_id") in pending:
                out.append((pending.pop(kw["tool_call_id"]), _text(m.get("blocks"))))
        return fmt, out
    if fmt == "openhands":
        pending = {}
        for m in traj:
            if m.get("role") == "assistant":
                for tc in _lit(m.get("tool_calls")) or []:
                    if isinstance(tc, dict) and tc.get("function", {}).get("name") == "execute_bash":
                        args = _lit(tc["function"].get("arguments")) or {}
                        pending[tc.get("id")] = args.get("command", "") if isinstance(args, dict) else str(args)
            elif m.get("role") == "tool" and m.get("tool_call_id") in pending:
                out.append((pending.pop(m["tool_call_id"]), _text(m.get("content"))))
        return fmt, out
    return fmt, out


def measure(raw_dir):
    result = {}
    for sub in sorted(os.listdir(raw_dir)):
        files = sorted(glob.glob(os.path.join(raw_dir, sub, "*.json")))
        r = {"runs": 0, "commands": 0, "searches": 0, "capped": 0, "filled": 0, "moved_on": 0, "formats": set()}
        for f in files:
            fmt, pr = pairs(json.load(open(f)))
            r["formats"].add(fmt)
            r["runs"] += 1
            cmds = [c for c, _ in pr]
            r["commands"] += len(cmds)
            for i, (c, o) in enumerate(pr):
                if not SEARCH.search(c):
                    continue
                r["searches"] += 1
                cap = cap_of(c)
                if cap is None:
                    continue
                r["capped"] += 1
                if len([l for l in body(o).splitlines() if l.strip()]) >= cap:
                    r["filled"] += 1
                    r["moved_on"] += followed_up(pattern_of(c), cap, cmds[i + 1:i + 7]) is False
        r["formats"] = sorted(r["formats"])
        result[sub] = r
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("raw", nargs="+")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    res = {}
    for d in args.raw:
        res.update(measure(d))
    json.dump(res, open(args.out, "w"), indent=1)
    for s, r in res.items():
        rate = f"{100 * r['capped'] / r['searches']:.0f}%" if r["searches"] else "-"
        print(f"{s:58} {','.join(r['formats']):10} runs={r['runs']:3} cmds={r['commands']:5} "
              f"searches={r['searches']:4} capped={r['capped']:4} ({rate}) filled={r['filled']:3} moved_on={r['moved_on']:3}")


if __name__ == "__main__":
    main()
