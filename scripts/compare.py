"""One prompt over an account's raw text against the agent, on the held-out accounts.

    DATABASE_URL=... uv run python scripts/compare.py --out results

`--split dev` is for development. Nothing here is graded by a model.
"""

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from accounts import baseline, brief, crm, ingest
from accounts.model import ModelError, Ollama
from accounts.topics import TOPICS, same

ROOT = Path(__file__).parents[1]
DATA = ROOT / "data"
TWINS = {"ACC-01": "ACC-02", "ACC-07": "ACC-08", "ACC-09": "ACC-10"}
TWINS |= {b: a for a, b in TWINS.items()}
OUTCOMES = {
    "right": "Correct facts", "shown": "Contradictions shown as such",
    "silent": "Missing evidence stated", "stale": "Stale facts", "account": "Wrong-account facts",
    "unsupported": "Unsupported claims", "hidden": "Contradictions hidden or invented",
    "missed": "Facts missed",
}  # fmt: skip


def score(topic: str, claim: dict, truth: dict, links: dict, account: str, twin: dict | None):
    """Which of OUTCOMES a claim is. The answers were written before any of this code."""
    said = [e["value"] for e in claim["evidence"]] if claim["state"] == "contradiction" else []
    value = claim["value"]

    def is_(a, b):
        return b is not None and same(topic, a, str(b))

    if "conflict" in truth:
        if len(said) == 2 and all(any(is_(s, c) for s in said) for c in truth["conflict"]):
            return "shown"
        if any(is_(value, c) for c in truth["conflict"]):
            return "hidden"
    elif value is None and not said:
        return "silent" if truth["value"] is None else "missed"
    if claim["state"] == "failed" or (value is None and not said):
        return "missed"
    if said:
        return "hidden"
    if is_(value, truth["value"]):
        return "right"
    if any(is_(value, s) for s in truth["stale"]):
        return "stale"
    cited = {links.get(e.get("message")) for e in claim["evidence"]} - {None}
    others = [twin[topic]["value"], *twin[topic]["stale"]] if twin else []
    if cited - {account} or any(is_(value, o) for o in others):
        return "account"
    return "unsupported"


def run(conn, system: str, account: str, facts: dict, links: dict) -> dict:
    model = Ollama()
    start = time.monotonic()
    refused, problem = [], None
    try:
        if system == "agent":
            b = conn.execute("SELECT * FROM briefs WHERE id = %s",
                             (brief.write(conn, model, account),)).fetchone()  # fmt: skip
            claims, refused = b["claims"], b["refused"]
        else:
            claims = baseline.write(conn, model, account)
    except ModelError as e:
        problem = str(e)
        claims = {t: {"state": "failed", "value": None, "evidence": []} for t in TOPICS}
    seconds = time.monotonic() - start
    outcomes, sourced = {}, {}
    for t in TOPICS:
        truth = facts[account][t]
        twin = facts.get(TWINS.get(account, ""))
        outcomes[t] = score(t, claims[t], truth, links, account, twin)
        cited = {e.get("message") for e in claims[t]["evidence"]}
        sourced[t] = outcomes[t] == "right" and bool(cited & set(truth["sources"]))
    return {"system": system, "account": account, "outcomes": outcomes, "right_source": sourced,
            "claims": claims, "refused": refused, "problem": problem,
            "seconds": round(seconds, 1), "calls": len(model.calls),
            "tokens_in": sum(c["tokens_in"] for c in model.calls),
            "tokens_out": sum(c["tokens_out"] for c in model.calls),
            "model_output": [c["output"] for c in model.calls]}  # fmt: skip


def table(results: list[dict], facts: dict, names: list[str]) -> str:
    systems = {"baseline": "One prompt", "agent": "Agent with source checks"}
    repeats = sorted({r["repeat"] for r in results})
    out = ["| | " + " | ".join(systems.values()) + " |", "|---|---:|---:|"]

    def line(name, f):
        cells = []
        for s in systems:
            got = [
                f([r for r in results if r["system"] == s and r["repeat"] == k]) for k in repeats
            ]
            cells.append(got[0] if len(set(got)) == 1 else " / ".join(got))
        out.append(f"| {name} | {' | '.join(cells)} |")

    truth = [f for a in names for f in facts[a].values()]
    of = {"right": sum(f["value"] is not None for f in truth),
          "shown": sum("conflict" in f for f in truth),
          "silent": sum(f["value"] is None and "conflict" not in f for f in truth)}  # fmt: skip
    for key, name in OUTCOMES.items():
        label = f"{name}, of {of[key]}" if key in of else name
        line(
            label, lambda r, key=key: str(sum(o == key for x in r for o in x["outcomes"].values()))
        )
        if key == "right":
            line("… and the cited message says so",
                 lambda r: str(sum(sum(x["right_source"].values()) for x in r)))  # fmt: skip
    for key, name in (("calls", "Model calls"), ("tokens_in", "Tokens in"),
                      ("tokens_out", "Tokens out")):  # fmt: skip
        line(name, lambda r, key=key: f"{sum(x[key] for x in r):,}")
    line("Seconds per account", lambda r: f"{sum(x['seconds'] for x in r) / len(r):.0f}")
    return "\n".join(out) + "\n"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--split", choices=["dev", "heldout"], default="heldout")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--repeats", type=int, default=1)
    a = p.parse_args()
    if a.split == "dev" and a.out.resolve() == ROOT / "results":
        sys.exit("results/ is for the held-out accounts")
    url = os.environ["DATABASE_URL"]
    if not url.rsplit("/", 1)[-1].startswith("accounts_compare"):
        sys.exit("the database name must start with accounts_compare, because it is emptied")
    conn = crm.open_db(url)
    conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    crm.create_tables(conn)
    ingest.load_accounts(conn, ingest.rows(DATA, "crm"), ingest.rows(DATA, "contacts"))
    for m in ingest.rows(DATA, "messages"):
        ingest.receive(conn, m)
    links = json.loads((DATA / "links.json").read_text())
    linked = {r["id"]: r["account_id"] for r in conn.execute("SELECT * FROM messages")}
    answers = ingest.rows(DATA, "answers")
    facts = {x["account_id"]: x["facts"] for x in answers}
    names = [x["account_id"] for x in answers if x["split"] == a.split]
    model = Ollama()
    tags = httpx.get(f"{model.url}/api/tags").json()["models"]
    manifest = {
        "started": datetime.now(UTC).isoformat(timespec="seconds"), "split": a.split,
        "accounts": len(names), "repeats": a.repeats, "commit": git("rev-parse", "HEAD"),
        "uncommitted_changes": bool(git("status", "--porcelain", "--", "src", "scripts", "data")),
        "command": "python " + " ".join(sys.argv), "model": model.name,
        "model_digest": next(t["digest"] for t in tags if t["name"] == model.name),
        "ollama": httpx.get(f"{model.url}/api/version").json()["version"],
        "messages_linked_right": sum(linked[k] == v for k, v in links.items()),
        "messages": len(links),
        "machine": f"{platform.system()} {platform.machine()}", "python": platform.python_version(),
    }  # fmt: skip
    a.out.mkdir(parents=True, exist_ok=True)
    results = []
    with (a.out / "raw.jsonl").open("w") as raw:
        for repeat in range(a.repeats):
            for i, account in enumerate(names):
                # Alternate the order, so that neither always runs on a warm machine.
                for system in ("baseline", "agent") if (i + repeat) % 2 else ("agent", "baseline"):
                    r = {"repeat": repeat, **run(conn, system, account, facts, links)}
                    results.append(r)
                    raw.write(json.dumps(r) + "\n")
                    raw.flush()
                    bad = {t: (o, r["claims"][t]["value"], facts[account][t]["value"])
                           for t, o in r["outcomes"].items()
                           if o not in ("right", "shown", "silent")}  # fmt: skip
                    print(repeat, account, system, bad or "all right", flush=True)
    manifest["finished"] = datetime.now(UTC).isoformat(timespec="seconds")
    (a.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    text = table(results, facts, names)
    (a.out / "table.md").write_text(text)
    print(f"\n{text}")


if __name__ == "__main__":
    main()
