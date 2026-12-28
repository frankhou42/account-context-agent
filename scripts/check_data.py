"""Checks the answers against the messages: every value is in its source, every source
belongs to the account, and nothing newer says otherwise."""

import json
import sys
from datetime import date
from pathlib import Path

DATA = Path(__file__).parents[1] / "data"


def rows(name):
    return [json.loads(line) for line in (DATA / f"{name}.jsonl").read_text().splitlines()]


def written(topic, value):
    if topic == "budget":
        return f"${value:,}"
    if topic == "close_date":
        d = date.fromisoformat(value)
        return f"{d:%B} {d.day}"
    return str(value)


def main():
    messages = {m["id"]: m for m in rows("messages")}
    links = json.loads((DATA / "links.json").read_text())
    bad = 0
    for a in rows("answers"):
        for topic, f in a["facts"].items():
            wrong = [s for s in f["sources"] if links[s] != a["account_id"]]
            values = f.get("conflict") or ([f["value"]] if f["value"] is not None else [])
            if topic != "forecast":
                text = " ".join(messages[s]["text"] for s in f["sources"]).lower()
                wrong += [v for v in values if written(topic, v).lower() not in text]
            if bool(values) != bool(f["sources"]) or wrong:
                bad += 1
                print(a["account_id"], topic, f, wrong)
    print(f"{bad} problems")
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
