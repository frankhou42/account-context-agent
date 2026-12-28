"""The agent that writes a brief.

For each topic the model chooses what to search for, says which of the found sentences are
about the topic, and reads the value from each of those. A second search looks for a later
change, or with other words if the first found nothing. It never decides alone what the
brief says: code checks that the value is in the sentence, takes the newest statement, and
shows a contradiction as one.
"""

import re

from psycopg import Connection
from psycopg.types.json import Jsonb

from .model import ModelError
from .search import search
from .topics import TOPICS, is_in, parse, same

ROUNDS = 2
TEXT = {"type": "string"}


def _object(**fields) -> dict:
    return {"type": "object", "properties": fields, "required": list(fields)}


SEARCH = _object(
    words={"type": "array", "items": TEXT, "minItems": 3, "maxItems": 10},
    sentences={"type": "array", "items": TEXT, "minItems": 3, "maxItems": 5},
)
CONTEXT = """We sell a software tool to companies. The messages are notes of our sales calls,
support tickets from the customer, and our own team chat."""
SEARCH_SYSTEM = (
    CONTEXT
    + """ You search the messages of one customer. You are told what to find out.
- words: up to 10 single words that a sentence about it could contain, everyday words and verbs too
- sentences: 5 short sentences, at most 10 words each, that would answer it. Write them the way the
  customer would say it on a call or a colleague would type it in the chat: plain and direct, each
  worded differently. In two of them the answer has changed. Invent the details.
Answer with JSON."""
)

SORT = _object(about={"type": "string", "enum": [*TOPICS, "nothing"]})
SORT_SYSTEM = (
    CONTEXT
    + """ Which topic is the sentence about?
- seats: number of seats, users or licenses
- budget: money the customer can spend per year
- decision_maker: who makes the final decision or signs off, not just who wrote or was on a call
- competitor: another vendor or product that the customer looks at, has a trial of, or drops
- close_date: the date on which the contract will be signed
- blocker: what is still missing or holds up the deal, or was holding it up and is solved
- region: country or region where data must be stored
- forecast: the customer said yes and the contract is being signed, or the project was stopped
- nothing: small talk, thanks, support questions, how the tool works, who took part in a call

Answer with JSON."""
)

READ_SYSTEM = (
    CONTEXT
    + """ You read one sentence and answer a question about the customer {name}.
- value: only the answer itself, as it is written in the sentence{extra}
- guess: true only if the writer says that they are guessing or not sure
- other_customer: true only if the sentence itself says that it is about another customer of ours.
  A competing product is not a customer.
- over: true only if the sentence says that the value itself is out, solved or no longer true

Answer with JSON."""
)


def lines(messages: list[dict]) -> str:
    return "\n\n".join(f"{m['id']} ({m['date']}, {m['source']}, {m['author']}):\n{m['text']}"
                       for m in messages)  # fmt: skip


def read(model, account: dict, topic: str, sentence: str) -> dict:
    """The value in one sentence, and whether it holds for this customer today."""
    extra, value, yes = "", TEXT, {"type": "boolean"}
    if topic == "forecast":
        extra = ", here: commit if they said yes, omitted if it was stopped or put on hold"
        value = {"type": "string", "enum": ["commit", "omitted"]}
    if topic == "blocker":
        extra = ", here: only the name of the missing thing, in at most 4 words"
    schema = _object(value=value, guess=yes, other_customer=yes, over=yes)
    ask = f'Sentence: "{said(sentence)}"\nQuestion: {TOPICS[topic]}?'
    return model.ask(READ_SYSTEM.format(name=account["name"], extra=extra), ask, schema, 80)


def check(topic: str, sentence: dict, item: dict) -> tuple[dict | None, str]:
    """The statement as we may use it, or the reason why we may not."""
    value = parse(topic, item.get("value"), sentence["date"])
    if value is None or not is_in(topic, value, sentence["text"], sentence["date"]):
        return None, "the value is not in the sentence"
    if item.get("other_customer") is not False:
        return None, "it is about another customer"
    if item.get("guess") is not False:
        return None, "it is a guess"
    # For the forecast, "stopped" is itself the answer.
    if item.get("over") is not False and topic != "forecast":
        return None, "it is over"
    return {"value": value, "quote": sentence["text"], "message": sentence["message_id"],
            "date": sentence["date"].isoformat(),
            "by": sentence["contact"] or sentence["author"]}, ""  # fmt: skip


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


def said(sentence: str) -> str:
    """The words without the speaker. With 'Ana: "' in front, the small model takes a plain
    statement for a guess. The brief shows the sentence as it is in the message."""
    return re.sub(r'^[^:"\u201c]{1,60}: ["\u201c]', "", sentence).strip('"\u201c\u201d ')


def about(model, sentence: str) -> str:
    """The one topic that the model puts this sentence under, or "nothing". It chooses between
    all topics and doesn't know which one is searched, so it has no reason to say yes."""
    ask = f'Sentence: "{said(sentence)}"\nWhich topic?'
    return str(model.ask(SORT_SYSTEM, ask, SORT, 30).get("about"))


def one_topic(conn, model, account: dict, topic: str, sorted_: dict) -> tuple[dict, list[dict]]:
    words: list[str] = []
    seen: set[str] = set()
    good, refused = [], []
    for round_ in range(ROUNDS):
        ask = f"Find out: {TOPICS[topic]}."
        known = settle(topic, good)["evidence"][:2]
        if known:
            ask += f' Somebody said: "{known[0]["quote"]}" Find out if this changed later.'
        elif round_:
            ask += f" You tried these words without success, so give others: {', '.join(words)}."
        out = model.ask(SEARCH_SYSTEM, ask, SEARCH, 400)
        chosen, examples = out.get("words"), out.get("sentences")
        if not isinstance(chosen, list) or not isinstance(examples, list):
            raise ModelError("the model gave no search words")
        chosen, examples = [str(w) for w in chosen], [str(e) for e in examples]
        words += chosen
        values = [] if topic == "forecast" else [k["value"] for k in known]
        found = search(conn, model, account["id"], chosen, examples, skip=seen, values=values)
        seen |= {s["text"] for s in found}
        for s in found:
            if s["text"] not in sorted_:
                sorted_[s["text"]] = about(model, s["text"])
            if sorted_[s["text"]] != topic:
                continue
            item = read(model, account, topic, s["text"])
            ok, why = check(topic, s, item)
            if ok:
                good.append(ok)
            else:
                refused.append({"topic": topic, "why": why, "message": s["message_id"],
                                "sentence": s["text"], "item": item})  # fmt: skip
    return settle(topic, good), refused


def write(conn: Connection, model, account_id: str) -> int:
    account = conn.execute("SELECT * FROM accounts WHERE id = %s", (account_id,)).fetchone()
    claims, refused = {}, []
    sorted_: dict[str, str] = {}  # each sentence is sorted once for a brief
    for topic in TOPICS:
        try:
            claims[topic], no = one_topic(conn, model, account, topic, sorted_)
            refused += no
        except ModelError as e:
            claims[topic] = {"state": "failed", "value": None, "evidence": [], "earlier": [],
                             "problem": str(e)}  # fmt: skip
    return conn.execute(
        "INSERT INTO briefs (account_id, claims, refused) VALUES (%s, %s, %s) RETURNING id",
        (account_id, Jsonb(claims), Jsonb(refused)),
    ).fetchone()["id"]
