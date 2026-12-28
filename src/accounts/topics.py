"""What a brief covers, and how a value of each topic is read and compared."""

import re
from datetime import date

TOPICS = {
    "seats": "how many seats (users, licenses) this customer wants",
    "budget": "how much money per year this customer can spend",
    "decision_maker": "the full name of the person who makes the final decision",
    "competitor": "the name of the other vendor that this customer is considering",
    "close_date": "the day on which this customer wants to sign, such as March 3",
    "blocker": "the one thing that must be solved before this customer can sign",
    "region": "the country or region where this customer's data must be stored",
    "forecast": "'commit' if the customer said yes and the contract is under way, 'omitted' if"
    " the project is stopped or on hold. An ordinary conversation is neither",
}
LABELS = {
    "seats": "Seats", "budget": "Budget per year", "decision_maker": "Decision maker",
    "competitor": "Competitor", "close_date": "Signing date", "blocker": "Blocker",
    "region": "Data region", "forecast": "Forecast",
}  # fmt: skip
FORECASTS = ("best case", "commit", "omitted")
MONTHS = ("january february march april may june july august september october november"
          " december").split()  # fmt: skip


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
    if not text or len(text) > 60 or text.lower() in ("none", "null", "unknown", "n/a"):
        return None
    return text.lower() if topic == "blocker" else text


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
