import os

import pytest

from accounts import crm, ingest
from accounts.topics import TOPICS

CRM = [
    {"account_id": "A", "name": "Test Bakery", "domain": "testbakery.example",
     "forecast": "best case", "seats": 50, "budget": None, "decision_maker": None,
     "competitor": None, "close_date": None, "blocker": None, "region": None},
    {"account_id": "B", "name": "Test Boats", "domain": "testboats.example",
     "forecast": "best case", "seats": 9, "budget": None, "decision_maker": None,
     "competitor": None, "close_date": None, "blocker": None, "region": None},
]  # fmt: skip
CONTACTS = [
    {"name": "Ana Lee", "account_id": "A", "email": "ana.lee@testbakery.example"},
    {"name": "Ben Roy", "account_id": "A", "email": "ben.roy@testbakery.example"},
    {"name": "Cy Moss", "account_id": "B", "email": "cy.moss@testboats.example"},
]


def message(id, text, date="2026-10-01", hint="ana.lee@testbakery.example", source="support"):
    return {"id": id, "source": source, "date": date, "author": "Ana Lee", "account_hint": hint,
            "text": text}  # fmt: skip


@pytest.fixture(scope="session")
def url():
    url = os.environ.get("TEST_DATABASE_URL")
    assert url, "set TEST_DATABASE_URL; `make test` does it for you"
    assert url.rsplit("/", 1)[-1].startswith("accounts_test"), "the database is emptied"
    return url


@pytest.fixture
def conn(url):
    with crm.open_db(url) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        crm.create_tables(c)
        ingest.load_accounts(c, CRM, CONTACTS)
        yield c


@pytest.fixture
def add(conn):
    def add(*args, **kw):
        ingest.receive(conn, message(*args, **kw))
        return conn.execute("SELECT * FROM messages WHERE id = %s", (args[0],)).fetchone()

    return add


class Script:
    """A model that finds fixed statements for one topic and nothing for the others.
    A statement is (part of a sentence, value, how), and how is {} or what it says otherwise."""

    def __init__(self, topic, *statements, words=("seats", "users", "year", "sign"), junk=None):
        self.topic, self.statements, self.words, self.junk = topic, statements, list(words), junk
        self.seen = []

    def embed(self, texts, kind):
        """Texts are close if they share these letters. Enough to tell sentences apart."""
        out = [[t.lower().count(c) + 0.01 for c in "seatbudgn"] for t in texts]
        return [[x / sum(y * y for y in v) ** 0.5 for x in v] for v in out]

    def ask(self, system, user, schema, limit=0):
        fields = schema["properties"]
        if "words" in fields:
            self.now = TOPICS[self.topic] in user
            return {"words": self.words if self.now else ["zzz"], "sentences": []}
        if "about" in fields:
            self.seen.append(user)
            if self.junk is not None:
                return self.junk
            return {"about": self.topic if self._said(user) else "nothing"}
        value, how = (*self._said(user), {})[:2]
        return {"value": value, "guess": False, "other_customer": False, "over": False} | how

    def _said(self, text):
        return next((s[1:] for s in self.statements if s[0] in text), ())
