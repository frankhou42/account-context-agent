"""Searches the sentences of one account and no other: by words and by meaning.

A message holds several topics, but a sentence usually only one. So the search returns
sentences, and the same small talk in ten messages takes one place and not ten.
"""

import re

from psycopg import Connection

RESULTS = 14
POOL = 30
# Of a sentence that was said more than once, the newest counts.
OWN = """WITH own AS (
    SELECT DISTINCT ON (s.text) s.message_id, s.place, s.text, s.vector, s.words,
           m.date, m.source, m.author, m.contact
    FROM sentences s JOIN messages m ON m.id = s.message_id
    WHERE m.account_id = %s AND m.same_as IS NULL
    ORDER BY s.text, m.date DESC, m.id, s.place)"""


def split(text: str) -> list[str]:
    end = r"(?:(?<=[.!?])|(?<=[.!?][\"\u201d]))\s+(?=[\"\u201cA-Z\d])"
    return [p for p in (x.strip() for x in re.split(end, text)) if re.search(r"\w", p)]


def embed_new(conn: Connection, model, account_id: str) -> None:
    """Splits the messages that came since the last search, and stores their vectors."""
    new = conn.execute(
        "SELECT id, text FROM messages m WHERE account_id = %s AND same_as IS NULL AND NOT EXISTS"
        " (SELECT 1 FROM sentences s WHERE s.message_id = m.id) ORDER BY id", (account_id,)
    ).fetchall()  # fmt: skip
    rows = [(m["id"], i, s) for m in new for i, s in enumerate(split(m["text"]))]
    if not rows:
        return
    vectors = model.embed([r[2] for r in rows], "document")
    with conn.transaction():
        for r, v in zip(rows, vectors, strict=True):
            conn.execute("INSERT INTO sentences VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                         (*r, v))  # fmt: skip


def by_words(conn: Connection, account_id: str, words: list[str]) -> list[str]:
    query = " OR ".join('"' + w.replace('"', " ") + '"' for w in words[:12])
    found = conn.execute(
        OWN + " SELECT text FROM own, websearch_to_tsquery('english', %s) q WHERE words @@ q"
        " ORDER BY ts_rank(words, q) DESC, date DESC, text LIMIT %s",
        (account_id, query, POOL),
    ).fetchall()  # fmt: skip
    return [r["text"] for r in found]


def by_meaning(conn: Connection, model, account_id: str, examples: list[str]) -> list[str]:
    """The sentences that are closest to one of the examples."""
    if not examples:
        return []
    wanted = model.embed(examples[:6], "query")
    near = {
        s["text"]: max(sum(a * b for a, b in zip(w, s["vector"], strict=True)) for w in wanted)
        for s in conn.execute(OWN + " SELECT text, vector FROM own ORDER BY text", (account_id,))
    }
    return sorted(near, key=lambda t: -near[t])[:POOL]


def search(conn, model, account_id, words: list[str], examples: list[str], skip=(), values=()):
    """The best sentences of both searches, the oldest first, without those in `skip`.

    Also every sentence with one of the `values` that are known already, and what is said right
    before and after it: "A is out. We take B now." says in the second sentence what replaced A.
    """
    embed_new(conn, model, account_id)
    score: dict[str, float] = {}
    for ranking in (by_words(conn, account_id, words),
                    by_meaning(conn, model, account_id, examples)):  # fmt: skip
        for place, text in enumerate(ranking):
            score[text] = score.get(text, 0) + 1 / (10 + place)
    best = sorted(score.keys() - set(skip), key=lambda t: (-score[t], t))[:RESULTS]
    return conn.execute(
        OWN + " SELECT message_id, date, source, author, contact, text FROM own"
        " WHERE (text = ANY(%s) OR EXISTS (SELECT 1 FROM own o, unnest(%s::text[]) v"
        " WHERE o.message_id = own.message_id AND abs(o.place - own.place) <= 1"
        " AND strpos(lower(o.text), lower(v)) > 0)) AND NOT text = ANY(%s)"
        " ORDER BY date, message_id, place",
        (account_id, best, list(values), list(skip)),
    ).fetchall()  # fmt: skip
