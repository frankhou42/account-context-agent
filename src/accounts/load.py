"""Loads the made-up data, and optionally briefs that were written before.

python -m accounts.load data [--split dev] [--briefs data/demo_briefs.jsonl]
python -m accounts.load data --split dev --write data/demo_briefs.jsonl
"""

import argparse
import json
import os
from pathlib import Path

from psycopg.types.json import Jsonb

from . import brief, crm, ingest
from .model import Ollama


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--split", choices=["dev", "heldout"], default="dev")
    p.add_argument("--briefs", type=Path)
    p.add_argument("--write", type=Path, help="write briefs with the model and save them here")
    a = p.parse_args()
    split = {x["account_id"] for x in ingest.rows(a.folder, "answers") if x["split"] == a.split}
    with crm.open_db(os.environ["DATABASE_URL"]) as conn:
        crm.create_tables(conn)
        accounts = [x for x in ingest.rows(a.folder, "crm") if x["account_id"] in split]
        contacts = [x for x in ingest.rows(a.folder, "contacts") if x["account_id"] in split]
        ingest.load_accounts(conn, accounts, contacts)
        new = 0
        hints = {h for x in accounts for h in (x["name"], x["name"].split()[0], x["domain"])}
        for m in ingest.rows(a.folder, "messages"):
            if m["account_hint"].rpartition("@")[2] in hints:
                new += ingest.receive(conn, m)
        print(f"{len(accounts)} accounts, {new} new messages")
        if a.write:
            with a.write.open("w") as f:
                for x in accounts:
                    b = brief.write(conn, Ollama(), x["account_id"])
                    row = conn.execute("SELECT account_id, claims, refused FROM briefs"
                                       " WHERE id = %s", (b,)).fetchone()  # fmt: skip
                    f.write(json.dumps(row) + "\n")
        for line in a.briefs.read_text().splitlines() if a.briefs else ():
            b = json.loads(line)
            if conn.execute(
                "SELECT 1 FROM briefs WHERE account_id = %s", (b["account_id"],)
            ).fetchone():
                continue
            new = conn.execute(
                "INSERT INTO briefs (account_id, claims, refused) VALUES (%s, %s, %s) RETURNING id",
                (b["account_id"], Jsonb(b["claims"]), Jsonb(b["refused"])),
            ).fetchone()["id"]  # fmt: skip
            print(b["account_id"], crm.propose(conn, new), "proposed updates")


if __name__ == "__main__":
    main()
