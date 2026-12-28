"""What a brief covers, and how a value of each topic is read and compared."""

import re
from datetime import date

TOPICS = {
    "seats": "how many seats, users or licenses the customer wants to buy (a number)",
    "budget": "how much money per year the customer can spend on our tool (an amount in dollars)",
    "decision_maker": "who at the customer makes the final decision to buy (a person's full name)",
    "competitor": "which other vendor or product the customer considers (its name)",
    "close_date": "on which day the customer wants to sign the contract (a date such as March 3)",
    "blocker": "which open problem or missing feature must be solved before the customer signs",
    "region": "in which country or region the customer's data must be stored or hosted",
    "forecast": "whether the deal is decided: 'commit' if the customer said yes and the contract is"
    " being signed, 'omitted' if the customer stopped the project or put it on hold",
}
LABELS = {
    "seats": "Seats", "budget": "Budget per year", "decision_maker": "Decision maker",
    "competitor": "Competitor", "close_date": "Signing date", "blocker": "Blocker",
    "region": "Data region", "forecast": "Forecast",
}  # fmt: skip
FORECASTS = ("best case", "commit", "omitted")
# Every word of a name starts with a capital letter, except such as "van" and "de".
# A person has a first and a last name.
WORD = r"[^\W\d_a-z][^\s\d,]*"
NAME = {"decision_maker": rf"{WORD}(?: (?:{WORD}|de|da|di|del|der|den|la|van|von|bin|al))* {WORD}",
        "competitor": rf"{WORD}(?: (?:{WORD}|of|and|for|the))*"}  # fmt: skip
MONTHS = ("january february march april may june july august september october november"
          " december").split()  # fmt: skip


NO_ANSWER = ("none", "null", "unknown", "n/a", "not specified", "unspecified", "not mentioned",
             "not stated", "no evidence", "nobody", "nothing")  # fmt: skip


def parse(topic: str, text, said: date | None = None) -> str | None:
    """The value in one common form, or None if the text holds no such value."""
    text = " ".join(str(text if text is not None else "").split())
    if topic in ("seats", "budget"):
        m = re.fullmatch(r"\D{0,12}?(\d{1,3}(?:,\d{3})+|\d+)(?:\.0+)?\s?([kK])?(?:\s.*)?", text)
        n = int(m[1].replace(",", "")) * (1000 if m[2] else 1) if m else 0
        return str(n) if n else None
    if topic == "close_date":
        return _date(text, said)
    if topic == "forecast":
        return text.lower() if text.lower() in FORECASTS else None
    text = re.sub(r"^the ", "", text.strip(" .\"'"), flags=re.I)
    if not text or len(text) > 60 or text.lower() in NO_ANSWER:
        return None
    if topic in ("decision_maker", "competitor") and not re.fullmatch(NAME[topic], text):
        return None
    if topic == "blocker":
        # The name of a thing, not the sentence about it.
        return text.lower() if len(text.split()) <= 5 else None
    return text


def _date(text: str, said: date | None) -> str | None:
    if m := re.search(r"\b(\d{4})-(\d\d)-(\d\d)\b", text):
        year, month, day = map(int, m.groups())
    elif m := re.search(rf"\b({'|'.join(MONTHS)})\.? (\d{{1,2}})\b(?:,? (\d{{4}}))?", text, re.I):
        month, day = MONTHS.index(m[1].lower()) + 1, int(m[2])
        if m[3] is None and said is None:
            return None
        # Without a year, it is the next such day after the message.
        year = int(m[3]) if m[3] else said.year + ((month, day) < (said.month, said.day))
    else:
        return None
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def same(topic: str, a: str | None, b: str | None) -> bool:
    return a is not None and b is not None and a.casefold() == b.casefold()


def is_in(topic: str, value: str, quote: str, said: date) -> bool:
    """Is the value really written in the quote?"""
    if topic == "forecast":
        return True  # a judgment about the quote, so there is nothing to look for
    if topic in ("seats", "budget"):
        found = re.findall(r"\d{1,3}(?:,\d{3})+\s?[kK]?|\d+\s?[kK]?", quote)
        return any(parse(topic, f) == value for f in found)
    if topic == "close_date":
        day = rf"(?:{'|'.join(MONTHS)})\.? \d{{1,2}}\b(?:,? \d{{4}})?"
        parts = re.findall(rf"{day}|\d{{4}}-\d\d-\d\d", quote, re.I)
        return any(_date(p, said) == value for p in parts)
    return value.casefold() in quote.casefold()
