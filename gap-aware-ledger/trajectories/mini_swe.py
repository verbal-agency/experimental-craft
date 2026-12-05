"""Read mini-SWE-agent trajectories from the SWE-bench experiments submissions.

Submissions to SWE-bench Verified (github.com/SWE-bench/experiments) store
trajectories in a public S3 bucket. mini-SWE-agent gives the model one tool,
`bash`, so partial reads are commands the model chooses (sed -n, head, grep |
head) rather than a viewer that announces "(N more lines below)".

Two message formats occur. Chat-style runs (Claude, Kimi, DeepSeek, GLM, ...)
have assistant messages with `content`, `reasoning_content` or
`thinking_blocks`, and `tool_calls`. OpenAI Responses-style runs (GPT-5.x)
store response objects whose reasoning is encrypted, so they carry commands
but almost no text. `normalize` turns both into a list of steps:

  {"role": "ai", "text": visible text + exposed reasoning, "commands": [...]}
  {"role": "obs", "text": command output}
"""
import ast
import json
import urllib.request

BUCKET = "https://swe-bench-submissions.s3.amazonaws.com"


def fetch(submission, instance_id, prefix="bash-only"):
    url = f"{BUCKET}/{prefix}/{submission}/trajs/{instance_id}/{instance_id}.traj.json"
    req = urllib.request.Request(url, headers={"User-Agent": "trajectory-coverage-study/0.1"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def list_instances(submission, prefix="bash-only"):
    import re
    keys, token = [], None
    while True:
        url = f"{BUCKET}/?list-type=2&prefix={prefix}/{submission}/trajs/&delimiter=/"
        if token:
            url += "&continuation-token=" + urllib.request.quote(token)
        x = urllib.request.urlopen(url, timeout=60).read().decode()
        keys += re.findall(r"<Prefix>[^<]*/trajs/([^/<]+)/</Prefix>", x)
        token = (re.findall(r"<NextContinuationToken>(.*?)</NextContinuationToken>", x) or [None])[0]
        if not token:
            return keys


def _maybe(v):
    if isinstance(v, str) and v[:1] in "[{":
        try:
            return ast.literal_eval(v)
        except (ValueError, SyntaxError):
            try:
                return json.loads(v)
            except ValueError:
                return v
    return v


def _thinking(blocks):
    out = []
    for b in blocks or []:
        if isinstance(b, dict):
            out.append(b.get("thinking") or b.get("text") or "")
    return "\n".join(out)


def normalize(traj):
    steps = []
    for m in traj.get("messages", []):
        role = m.get("role") or m.get("type")
        if role == "assistant":
            text = "\n".join(x for x in ((m.get("content") if isinstance(m.get("content"), str) else ""),
                                         m.get("reasoning_content") or "", _thinking(m.get("thinking_blocks"))) if x)
            cmds = []
            for tc in m.get("tool_calls") or []:
                try:
                    cmds.append(json.loads(tc["function"]["arguments"]).get("command", ""))
                except (KeyError, ValueError, TypeError):
                    pass
            steps.append({"role": "ai", "text": text, "commands": cmds})
        elif role in ("tool", "function_call_output"):
            out = m.get("content") if role == "tool" else m.get("output")
            steps.append({"role": "obs", "text": out if isinstance(out, str) else json.dumps(out)})
        elif role is None and m.get("object") == "response":
            texts, cmds = [], []
            for item in _maybe(m.get("output")) or []:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "message":
                    texts += [c.get("text", "") for c in item.get("content") or [] if isinstance(c, dict)]
                elif item.get("type") == "reasoning":
                    texts += [s.get("text", "") for s in item.get("summary") or [] if isinstance(s, dict)]
                elif item.get("type") == "function_call":
                    try:
                        cmds.append(json.loads(item["arguments"]).get("command", ""))
                    except (KeyError, ValueError):
                        pass
            steps.append({"role": "ai", "text": "\n".join(t for t in texts if t), "commands": cmds})
    return steps
