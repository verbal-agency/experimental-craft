"""Model adapters. Each returns the final text, accepted and rejected tool calls, and token usage."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_ROUNDS = 6
MODELS = {
    "claude-opus": {"provider": "anthropic", "model": "claude-opus-5-5"},
    "claude-haiku": {"provider": "anthropic", "model": "claude-haiku-5-5"},
    "openai": {"provider": "openai", "model": "gpt-6.2-sol"},
    "mistral-small": {"provider": "mistral", "model": "ministral-8b-latest"},
}
JUDGES = {
    "judge-claude": {"provider": "anthropic", "model": "claude-sonnet-5-5"},
    "judge-openai": {"provider": "openai", "model": "gpt-6.2-sol"},
}


def env():
    out = {}
    for line in (ROOT / ".env").read_text().splitlines():
        line = line.strip().removeprefix("export ")
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip("'\"")
    return out


def _tools(tool):
    """One tool (handler takes the input) or a list of tools (handler takes name and input)."""
    if isinstance(tool, list):
        return tool, (lambda h: lambda name, args: h(name, args))
    return ([tool] if tool else []), (lambda h: lambda name, args: h(args))


def _anthropic(cfg, system, user, tool, handler):
    import anthropic
    client = anthropic.Anthropic(api_key=env()["ANTHROPIC_API_KEY"], max_retries=5)
    messages, calls, usage = [{"role": "user", "content": user}], [], [0, 0]
    kwargs = {"model": cfg["model"], "max_tokens": 8000, "system": system}
    tools, wrap = _tools(tool)
    handler = wrap(handler) if handler else None
    if tools:
        kwargs["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools]
    for _ in range(MAX_ROUNDS):
        resp = client.messages.create(messages=messages, **kwargs)
        usage[0] += resp.usage.input_tokens
        usage[1] += resp.usage.output_tokens
        text = "".join(b.text for b in resp.content if b.type == "text")
        if resp.stop_reason != "tool_use":
            return {"text": text, "calls": calls, "usage": usage, "stop": resp.stop_reason}
        messages.append({"role": "assistant", "content": resp.content})
        results = []
        for b in resp.content:
            if b.type == "tool_use":
                ok, note = handler(b.name, b.input)
                calls.append({"name": b.name, "input": b.input, "accepted": ok, "note": note})
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": note, "is_error": not ok})
        messages.append({"role": "user", "content": results})
    return {"text": text, "calls": calls, "usage": usage, "stop": "max_rounds"}


def _openai_like(cfg, system, user, tool, handler):
    import openai
    keys = env()
    mistral = cfg["provider"] == "mistral"
    client = openai.OpenAI(api_key=keys["MISTRAL_API_KEY" if mistral else "OPENAI_API_KEY"], max_retries=5,
                           base_url="https://api.mistral.ai/v1" if mistral else None)
    messages, calls, usage = [{"role": "system", "content": system}, {"role": "user", "content": user}], [], [0, 0]
    kwargs = {"model": cfg["model"], ("max_tokens" if mistral else "max_completion_tokens"): 8000}
    tools, wrap = _tools(tool)
    handler = wrap(handler) if handler else None
    if tools:
        kwargs["tools"] = [{"type": "function", "function": t} for t in tools]
    for _ in range(MAX_ROUNDS):
        resp = client.chat.completions.create(messages=messages, **kwargs)
        usage[0] += resp.usage.prompt_tokens
        usage[1] += resp.usage.completion_tokens
        msg, stop = resp.choices[0].message, resp.choices[0].finish_reason
        text = msg.content or ""
        if not msg.tool_calls:
            return {"text": text, "calls": calls, "usage": usage, "stop": stop}
        messages.append({"role": "assistant", "content": text, "tool_calls": [
            {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
            for c in msg.tool_calls]})
        for c in msg.tool_calls:
            try:
                args = json.loads(c.function.arguments)
                ok, note = handler(c.function.name, args)
            except json.JSONDecodeError:
                args, ok, note = c.function.arguments, False, "rejected: arguments were not valid JSON"
            calls.append({"name": c.function.name, "input": args, "accepted": ok, "note": note})
            row = {"role": "tool", "tool_call_id": c.id, "content": note}
            if mistral:
                row["name"] = c.function.name
            messages.append(row)
    return {"text": text, "calls": calls, "usage": usage, "stop": "max_rounds"}


def _openai_responses(cfg, system, user, tool, handler):
    """OpenAI via the Responses API. Chat completions rejects function tools on reasoning models."""
    import openai
    client = openai.OpenAI(api_key=env()["OPENAI_API_KEY"], max_retries=5)
    kwargs = {"model": cfg["model"], "instructions": system, "max_output_tokens": 8000}
    tools, wrap = _tools(tool)
    handler = wrap(handler) if handler else None
    if tools:
        kwargs["tools"] = [{"type": "function", **t} for t in tools]
    calls, usage, inp, prev = [], [0, 0], [{"role": "user", "content": user}], None
    for _ in range(MAX_ROUNDS):
        resp = client.responses.create(input=inp, previous_response_id=prev, **kwargs)
        usage[0] += resp.usage.input_tokens
        usage[1] += resp.usage.output_tokens
        fcs = [o for o in resp.output if o.type == "function_call"]
        if not fcs:
            return {"text": resp.output_text, "calls": calls, "usage": usage, "stop": resp.status}
        inp, prev = [], resp.id
        for c in fcs:
            try:
                args = json.loads(c.arguments)
                ok, note = handler(c.name, args)
            except json.JSONDecodeError:
                args, ok, note = c.arguments, False, "rejected: arguments were not valid JSON"
            calls.append({"name": c.name, "input": args, "accepted": ok, "note": note})
            inp.append({"type": "function_call_output", "call_id": c.call_id, "output": note})
    return {"text": resp.output_text, "calls": calls, "usage": usage, "stop": "max_rounds"}


def complete(cfg, system, user, tool=None, handler=None):
    fn = {"anthropic": _anthropic, "openai": _openai_responses}.get(cfg["provider"], _openai_like)
    return fn(cfg, system, user, tool, handler)
