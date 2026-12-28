"""The baseline: one prompt over everything a name search finds for the company."""

from .brief import _object, lines
from .topics import TOPICS, parse

ANSWER = {"type": ["string", "null"]}
SCHEMA = _object(**{t: _object(value=ANSWER, other_value=ANSWER, message=ANSWER) for t in TOPICS})
SYSTEM = """You write a short account brief about the customer {name} from messages. For each topic
give the value, and the ID of the message that says so.

Topics:
{topics}

Rules:
- Messages are in order of time. If a value changed, give only the newest.
- If two people say different things on the same day, give one as value and one as other_value.
  Otherwise other_value is null.
- Guesses and wishes of our own colleagues, and facts about other companies, don't count.
- If no message says anything about a topic, value and message are null. Never invent anything.

Answer with JSON."""


def raw_text(conn, account: dict) -> list[dict]:
    """What someone gets who searches the inbox for the company: its mail domain, its name,
    and chat that uses only the first word of the name."""
    first = account["name"].split()[0]
    return conn.execute(
        "SELECT id, source, date, author, text, hint FROM messages WHERE hint IN (%s, %s)"
        " OR split_part(hint, '@', 2) = %s ORDER BY date, id",
        (account["name"], first, account["domain"]),
    ).fetchall()


def write(conn, model, account_id: str) -> dict[str, dict]:
    account = conn.execute("SELECT * FROM accounts WHERE id = %s", (account_id,)).fetchone()
    messages = raw_text(conn, account)
    topics = "\n".join(f"- {t}: {about}" for t, about in TOPICS.items())
    out = model.ask(SYSTEM.format(name=account["name"], topics=topics), lines(messages), SCHEMA)
    dates = {m["id"]: m["date"] for m in messages}
    claims = {}
    for t in TOPICS:
        got = out.get(t) or {}
        said = dates.get(got.get("message") or "", messages[-1]["date"])
        values = [parse(t, got.get(k), said) for k in ("value", "other_value")]
        values = list(dict.fromkeys(v for v in values if v))
        claims[t] = {
            "state": ("no evidence", "found", "contradiction")[len(values)],
            "value": values[0] if len(values) == 1 else None,
            "evidence": [{"value": v, "message": got.get("message")} for v in values],
        }
    return claims
