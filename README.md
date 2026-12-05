# Experimental Craft

## The quiet night problem

At 08:00 no checkout alerts are firing. Can an on-call agent conclude that none fired overnight? An alert could have fired and resolved while its subscription was disconnected. This experiment compares five client designs on the same synthetic outages, including that pair of histories.

From the repository root with Python 3.10 or later, run

```sh
python3 quiet_night.py
```

The command prints the comparison and runs the canary, subscription and webhook tests. It needs no API keys, network connection or third-party packages. Look at the `flap_in_gap` row. The current-state client promotes the canary after the alert has cleared. The client that checks retained history holds it. In `downstream_flap_seen`, every design promotes incorrectly because its relevance rule overlooks a payments alert. These scripted outcomes demonstrate what each design can infer. They do not estimate production failure rates.

[Experiment and results](gap-aware-ledger/README.md#the-canary-experiment) · [Decision rules](gap-aware-ledger/canary/designs.py) · [MCP coverage adapter](gap-aware-ledger/gap_ledger/mcp.py) · [Canary tests](gap-aware-ledger/tests/test_canary.py)

## Reproduce the broader research

Run the full suite, including the trajectory analysis, with [uv](https://docs.astral.sh/uv/). The first run downloads the locked research dependencies.

```sh
uv run --locked --extra research python -m unittest discover
```

The [research notebook](gap-aware-ledger/research-notebook.md) separates the synthetic demos, saved model experiments and their limitations. Live provider calls are optional and outside both commands above.

## Reuse

Original code is available under the [MIT License](LICENSE). See [data and attribution](NOTICE.md) for upstream material.
