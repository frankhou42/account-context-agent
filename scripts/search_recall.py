"""Does the search find the message that states the fact? Development accounts only.

It separates the two ways to lose a fact: the search doesn't show it, or the model reads over it.
"""

import os
import sys
from pathlib import Path

from accounts import brief, crm, ingest
from accounts.model import Ollama
from accounts.search import search
from accounts.topics import TOPICS, is_in

DATA = Path(__file__).parents[1] / "data"
url = os.environ["DATABASE_URL"]
if not url.rsplit("/", 1)[-1].startswith("accounts_compare"):
    sys.exit("the database name must start with accounts_compare, because it is emptied")
conn = crm.open_db(url)
conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
crm.create_tables(conn)
ingest.load_accounts(conn, ingest.rows(DATA, "crm"), ingest.rows(DATA, "contacts"))
for m in ingest.rows(DATA, "messages"):
    ingest.receive(conn, m)
model = Ollama()
total = hit = 0
asked = {
    t: model.ask(brief.SEARCH_SYSTEM, f"Find out: {TOPICS[t]}.", brief.SEARCH, 400) for t in TOPICS
}
for a in ingest.rows(DATA, "answers"):
    if a["split"] != "dev":
        continue
    for t, f in a["facts"].items():
        if not f["sources"]:
            continue
        found = search(conn, model, a["account_id"], asked[t]["words"], asked[t]["sentences"])
        said = [s for s in found if s["message_id"] in f["sources"]]
        want = [str(v) for v in f.get("conflict", [f["value"]])]
        total += 1
        if all(any(is_in(t, v, s["text"], s["date"]) for s in said) for v in want):
            hit += 1
        else:
            print("not found:", a["account_id"], t, f["sources"])
print(f"the search shows the sentence for {hit} of {total} facts")
