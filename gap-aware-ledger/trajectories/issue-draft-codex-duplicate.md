<!-- Posted as https://github.com/SWE-bench/experiments/issues/532 on 2026-12-04 by verbal-agency. -->

**Title:** `20260219_mini-v2.0.0_gpt-5-2-codex`: every trajectory file is byte-identical to `20260217_mini-v2.0.0_gpt-5-2-high`

## Summary

The trajectory folder for the GPT 5.2 Codex bash-only entry appears to contain the GPT 5.2 (high) runs. All 501 files under its `trajs/` prefix have the same MD5 checksum and size as the file of the same name in the GPT 5.2 (high) submission, and the responses inside them name `gpt-5.2-2025-12-11`.

The entry's Docent collection shows the same GPT 5.2 (high) runs. The only public trace of separate Codex runs is the entry's metadata, which reports a different total cost and a different number of calls per instance.

## Details

| | `20260217_mini-v2.0.0_gpt-5-2-high` | `20260219_mini-v2.0.0_gpt-5-2-codex` |
|---|---:|---:|
| Objects under `bash-only/<entry>/trajs/` | 503 | 501 |
| Upload date (S3 `LastModified`) | 2026-02-17 | 2026-02-19 |
| Objects with the same key in both | 501 | 501 |
| Same ETag and size | 501 | 501 |
| Different | 0 | 0 |
| `metadata.yaml` `resolved` | 72.8 | 72.8 |
| `metadata.yaml` `cost` | 236.78 | 224.71 |
| `metadata.yaml` `instance_calls` | 35.046 | 28.072 |
| `per_instance_details.json` | present | missing |

- None of the ETags are multipart, so each is the plain MD5 of the object.
- The 501 shared objects are the 500 `.traj.json` files and `minisweagent.log`. The run log is identical too.
- The two objects that exist only in the GPT 5.2 (high) folder are `preds.json` and the `sb-cli-reports/` JSON.
- I downloaded 40 of the Codex trajectories and compared them byte for byte with the GPT 5.2 (high) ones: all 40 are identical, and every response object in them has `"model": "gpt-5.2-2025-12-11"`.
- The missing `per_instance_details.json` for this entry is also listed in #524.
- The entry's Docent collection (`trajs_docent`, titled `20260219_mini-v2.0.0_gpt-5-2-codex`) also appears to hold the GPT 5.2 (high) runs. On its first page of 100 runs, every run's `api_calls` and `instance_cost` equal the values for the same instance in the GPT 5.2 (high) `per_instance_details.json`. The mean is 34.98 calls per run, against 35.046 in the GPT 5.2 (high) metadata and 28.072 in the Codex metadata.
- On those same 100 runs, the Docent `scores.resolved` value differs from the GPT 5.2 (high) `per_instance_details.json` for 12 instances, 6 in each direction, with 67 resolved on both sides. I do not know which is correct. Examples: `django__django-13512` and `sympy__sympy-15976` (resolved in Docent only), `sphinx-doc__sphinx-11445` and `sympy__sympy-23413` (resolved in the per-instance file only).

## To reproduce

No credentials are needed.

```python
import re, urllib.parse, urllib.request

BUCKET = "https://swe-bench-submissions.s3.amazonaws.com"

def listing(prefix):
    out, token = {}, None
    while True:
        url = f"{BUCKET}/?list-type=2&prefix={prefix}"
        if token:
            url += "&continuation-token=" + urllib.parse.quote(token, safe="")
        xml = urllib.request.urlopen(url, timeout=60).read().decode()
        for key, etag, size in re.findall(
                r"<Key>(.*?)</Key><LastModified>.*?</LastModified><ETag>(.*?)</ETag>.*?<Size>(\d+)</Size>", xml):
            out[key[len(prefix):]] = (etag, int(size))
        token = (re.findall(r"<NextContinuationToken>(.*?)</NextContinuationToken>", xml) or [None])[0]
        if not token:
            return out

high = listing("bash-only/20260217_mini-v2.0.0_gpt-5-2-high/trajs/")
codex = listing("bash-only/20260219_mini-v2.0.0_gpt-5-2-codex/trajs/")
common = set(high) & set(codex)
print(len(high), len(codex), len(common), sum(high[k] == codex[k] for k in common))
# 503 501 501 501
```

## Questions

1. Do the Codex trajectories still exist, and could they be uploaded to S3 and Docent?
2. Is the 72.8 in the Codex entry's metadata from the Codex runs? It is the same figure as GPT 5.2 (high), and without a `per_instance_details.json` it cannot be checked from the public files.
3. For GPT 5.2 (high), which per-instance results are authoritative: `per_instance_details.json` or the `scores.resolved` values in Docent?

I checked only the first 100 of the 500 runs in the Docent collection.
