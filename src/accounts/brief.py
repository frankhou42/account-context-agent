"""The agent that writes a brief.

For each topic the model chooses search words, reads what the search returns, and lists
the statements it finds. It never decides alone what the brief says: code checks each
statement against its message, takes the newest one, and shows a contradiction as one.
"""

from psycopg import Connection
from psycopg.types.json import Jsonb

from .model import ModelError
from .topics import TOPICS, is_in, parse, same

RESULTS = 12
ROUNDS = 2
TEXT = {"type": "string"}


def _object(**fields) -> dict:
    return {"type": "object", "properties": fields, "required": list(fields)}


SEARCH = _object(words={"type": "array", "items": TEXT, "minItems": 3, "maxItems": 12})
CONTEXT = """We sell a software tool to companies. The messages are notes of our sales calls,
support tickets from the customer, and our own team chat."""
SEARCH_SYSTEM = (
    CONTEXT
    + """ You search the messages of one customer with a word search. You are
told what to find out. Give 8 to 12 single words that a sentence about it could contain. Think of
how people would say it in a sentence, and include verbs and everyday words. Answer with JSON."""
)

READ = _object(
    statements={
        "type": "array",
        "items": _object(
            message=TEXT,
            quote=TEXT,
            value=TEXT,
            kind={"type": "string", "enum": ["now", "before", "guess", "someone else"]},
        ),
    }
)
READ_SYSTEM = (
    CONTEXT
    + """ You read messages about the customer {name} and answer one question:
{topic}?

List every statement that answers the question:
- message: the ID of the message, such as MSG-0001
- quote: the sentence, copied exactly from the message
- value: only the answer itself, as it is written in the quote{extra}
- kind: "now" if this is what the customer wants or says. "before" if the same sentence says that
  this value was replaced or is solved. "guess" if one of us only guesses or wishes.
  "someone else" if the sentence is about a different customer than {name}, or about ourselves.

Rules:
- One sentence can name an old and a new value. List both, the old one as "before".
- Most messages don't answer the question. Leave them out, whatever else they say.
- If no message answers it, the list is empty. Never invent anything.
Answer with JSON."""
)


def search(conn: Connection, account_id: str, words: list[str]) -> list[dict]:
    """The best messages of this account and no other, oldest first."""
    query = " OR ".join('"' + str(w).replace('"', " ") + '"' for w in words[:12])
    found = conn.execute(
        "SELECT id, source, date, author, text, contact FROM messages,"
        " websearch_to_tsquery('english', %s) q WHERE account_id = %s AND same_as IS NULL"
        " AND words @@ q ORDER BY ts_rank(words, q) DESC, date DESC LIMIT %s",
        (query, account_id, RESULTS),
    ).fetchall()  # fmt: skip
    return sorted(found, key=lambda m: (m["date"], m["id"]))


def lines(messages: list[dict]) -> str:
    return "\n".join(f"[{m['id']}, {m['date']}, {m['source']} by {m['author']}] {m['text']}"
                     for m in messages)  # fmt: skip


def flat(text: str) -> str:
    text = text.replace("“", '"').replace("”", '"').replace("’", "'")
    return " ".join(text.split()).strip(' "').casefold()


def check(topic: str, item, shown: dict[str, dict]) -> tuple[dict | None, str]:
    """The statement as we may use it, or the reason why we may not."""
    if not isinstance(item, dict) or not all(isinstance(item.get(k), str) for k in (
            "message", "quote", "value", "kind")):  # fmt: skip
        return None, "not a complete statement"
    m = shown.get(item["message"].strip(" []"))
    if m is None:
        return None, "the message was not among the search results"
    if not flat(item["quote"]) or flat(item["quote"]) not in flat(m["text"]):
        return None, "the quote is not in the message"
    value = parse(topic, item["value"], m["date"])
    if value is None or not is_in(topic, value, item["quote"], m["date"]):
        return None, "the value is not in the quote"
    if item["kind"] != "now":
        return None, item["kind"]
    return {"value": value, "quote": item["quote"].strip(), "message": m["id"],
            "date": m["date"].isoformat(), "by": m["contact"] or m["author"]}, ""  # fmt: skip


def settle(topic: str, statements: list[dict]) -> dict:
    """What the brief says about a topic: the newest statement, both sides of a
    contradiction, or that there is no evidence."""
    if not statements:
        return {"state": "no evidence", "value": None, "evidence": [], "earlier": []}
    newest = max(s["date"] for s in statements)
    now = [s for s in statements if s["date"] == newest]
    values: list[dict] = []
    for s in now:
        if not any(same(topic, s["value"], v["value"]) for v in values):
            values.append(s)
    earlier = [s for s in statements if s["date"] < newest
               and not any(same(topic, s["value"], v["value"]) for v in values)]  # fmt: skip
    if len(values) > 1:
        return {"state": "contradiction", "value": None, "evidence": values, "earlier": earlier}
    agree = [s for s in statements if same(topic, s["value"], values[0]["value"])]
    return {"state": "found", "value": values[0]["value"], "earlier": earlier,
            "evidence": sorted(agree, key=lambda s: s["date"], reverse=True)}  # fmt: skip


def one_topic(conn: Connection, model, account: dict, topic: str) -> tuple[dict, list[dict]]:
    shown: dict[str, dict] = {}
    words: list[str] = []
    refused: list[dict] = []
    for _ in range(ROUNDS):
        ask = f"Find out: {TOPICS[topic]}."
        if words:
            ask += f" You tried these words without success, so give others: {', '.join(words)}."
        chosen = model.ask(SEARCH_SYSTEM, ask, SEARCH, 200).get("words")
        if not isinstance(chosen, list):
            raise ModelError("the model gave no search words")
        words += [str(w) for w in chosen]
        found = search(conn, account["id"], [str(w) for w in chosen])
        shown |= {m["id"]: m for m in found}
        if not found:
            continue
        extra = ", or for this question: commit or omitted" if topic == "forecast" else ""
        system = READ_SYSTEM.format(name=account["name"], topic=TOPICS[topic], extra=extra)
        items = model.ask(system, lines(found), READ).get("statements")
        if not isinstance(items, list):
            raise ModelError("the model gave no list of statements")
        good = []
        for item in items:
            ok, why = check(topic, item, shown)
            if ok:
                good.append(ok)
            else:
                refused.append({"topic": topic, "why": why, "item": item})
        if good:
            return settle(topic, good), refused
    return settle(topic, []), refused


def write(conn: Connection, model, account_id: str) -> int:
    account = conn.execute("SELECT * FROM accounts WHERE id = %s", (account_id,)).fetchone()
    claims, refused = {}, []
    for topic in TOPICS:
        try:
            claims[topic], no = one_topic(conn, model, account, topic)
            refused += no
        except ModelError as e:
            claims[topic] = {"state": "failed", "value": None, "evidence": [], "earlier": [],
                             "problem": str(e)}  # fmt: skip
    return conn.execute(
        "INSERT INTO briefs (account_id, claims, refused) VALUES (%s, %s, %s) RETURNING id",
        (account_id, Jsonb(claims), Jsonb(refused)),
    ).fetchone()["id"]
