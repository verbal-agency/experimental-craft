"""Read task, model, outcome and exit status for every run in all 12 shards, without the trajectories.

Uses HTTP range requests, so only a few MB are transferred. Writes shardmeta.parquet in the current folder.
"""
import sys, fsspec, pyarrow.parquet as pq, pandas as pd
BASE = "https://huggingface.co/datasets/nebius/SWE-agent-trajectories/resolve/main/data/train-{:05d}-of-00012.parquet"
fs = fsspec.filesystem("http")
out = []
for i in range(12):
    with fs.open(BASE.format(i), block_size=1 << 20) as f:
        pf = pq.ParquetFile(f)
        md = pf.metadata
        t = pf.read(columns=["instance_id", "model_name", "target", "exit_status"]).to_pandas()
        t["shard"] = i
        t["row"] = range(len(t))
        t["row_group"] = sum(([g] * md.row_group(g).num_rows for g in range(md.num_row_groups)), [])
        out.append(t)
        print(i, len(t), "row groups", md.num_row_groups, file=sys.stderr)
pd.concat(out).to_parquet("shardmeta.parquet")
