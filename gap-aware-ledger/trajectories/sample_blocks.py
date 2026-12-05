"""Download one random row group from each of shards 1-11, trajectories included (about 12 MB each).

Run from an empty data folder that contains data/swe-traj/. Seeded, so it picks the same blocks every time.
"""
import random, sys, fsspec, pyarrow.parquet as pq
BASE = "https://huggingface.co/datasets/nebius/SWE-agent-trajectories/resolve/main/data/train-{:05d}-of-00012.parquet"
fs = fsspec.filesystem("http")
rng = random.Random(20261204)
for i in range(1, 12):
    g = rng.randrange(7)
    with fs.open(BASE.format(i), block_size=4 << 20) as f:
        t = pq.ParquetFile(f).read_row_group(g, columns=["instance_id", "model_name", "target", "exit_status", "trajectory"])
    pq.write_table(t, f"data/swe-traj/shard{i:02d}-rg{g}.parquet")
    print(i, g, t.num_rows, file=sys.stderr)
