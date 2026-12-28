"""The baseline: one prompt over everything a name search finds for the company."""

import re

from .brief import CONTEXT, _object, lines
from .topics import TOPICS, parse

ANSWER = {"type": ["string", "null"]}
SCHEMA = _object(**{t: _object(quote=ANSWER, message=ANSWER, value=ANSWER, other_value=ANSWER)
                    for t in TOPICS})  # fmt: skip
SYSTEM = (
    CONTEXT
    + """ You write a short account brief about the customer {name}. For each topic give:
- quote: the sentence that says it, copied exactly from a message
- message: the ID of that message, such as MSG-0001
- value: only the answer itself, as it is written in the quote
- other_value: null, or the second value if two people say different things on the same day

Topics:
{topics}

Rules:
- The newest messages come first. If a value changed, take the first one that you find.
- Guesses and wishes of our own colleagues, and facts about other customers, don't count.
- If no message says anything about a topic, all four are null. Never invent anything.

Answer with JSON."""
)


def raw_text(conn, account: dict) -> list[dict]:
    """What someone gets who searches the inbox for the company: its mail domain, its name,
    and chat that uses only the first word of the name."""
    first = account["name"].split()[0]
    return conn.execute(
        "SELECT id, source, date, author, text, hint FROM messages WHERE hint IN (%s, %s)"
        " OR split_part(hint, '@', 2) = %s ORDER BY date DESC, id DESC",
        (account["name"], first, account["domain"]),
    ).fetchall()


def write(conn, model, account_id: str) -> dict[str, dict]:
    account = conn.execute("SELECT * FROM accounts WHERE id = %s", (account_id,)).fetchone()
    messages = raw_text(conn, account)
    topics = "\n".join(f"- {t}: {about}" for t, about in TOPICS.items())
    ask = f"{lines(messages)}\n\nWrite the brief about {account['name']} now, one entry per topic."
    out = model.ask(SYSTEM.format(name=account["name"], topics=topics), ask, SCHEMA, 1500)
    dates = {m["id"]: m["date"] for m in messages}
    claims = {}
    for t in TOPICS:
        got = out.get(t) or {}
        id = re.search(r"MSG-\d+", str(got.get("message")))
        id = id and id[0]
        said = dates.get(id, messages[0]["date"])
        values = [parse(t, got.get(k), said) for k in ("value", "other_value")]
        values = list(dict.fromkeys(v for v in values if v))
        claims[t] = {
            "state": ("no evidence", "found", "contradiction")[len(values)],
            "value": values[0] if len(values) == 1 else None,
            "evidence": [{"value": v, "message": id} for v in values],
        }
    return claims
