"""Counts the headline numbers again from results/raw.jsonl, without the code of compare.py.

    uv run python scripts/recount.py results

It compares the claims with data/answers.jsonl using its own, simpler rules.
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

folder = Path(sys.argv[1])
data = Path(__file__).parents[1] / "data"
answers = {a["account_id"]: a["facts"] for a in map(json.loads, (data / "answers.jsonl").open())}


def plain(value) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


count: dict[tuple, Counter] = {}
for r in map(json.loads, (folder / "raw.jsonl").open()):
    n = count.setdefault((r["system"], r["repeat"]), Counter())
    n["tokens"] += r["tokens_in"] + r["tokens_out"]
    for topic, truth in answers[r["account"]].items():
        claim = r["claims"][topic]
        cited = {e.get("message") for e in claim["evidence"]}
        two = sorted({plain(e["value"]) for e in claim["evidence"]}) if (
            claim["state"] == "contradiction") else []  # fmt: skip
        n["topics"] += 1
        if "conflict" in truth:
            n["contradictions"] += 1
            n["contradictions shown"] += two == sorted(plain(c) for c in truth["conflict"])
        elif truth["value"] is None:
            n["nothing to say"] += 1
            n["says so"] += claim["value"] is None and not two and claim["state"] != "failed"
        else:
            n["facts"] += 1
            right = claim["value"] is not None and plain(claim["value"]) == plain(truth["value"])
            n["facts right"] += right
            n["facts right, right source"] += right and bool(cited & set(truth["sources"]))
        true = [truth["value"]] if truth["value"] is not None else []
        n["wrong values given"] += claim["value"] is not None and plain(claim["value"]) not in map(
            plain, true)  # fmt: skip
for key, n in sorted(count.items()):
    print(*key, dict(n))
