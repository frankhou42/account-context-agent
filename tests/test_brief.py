from datetime import date

import pytest
from conftest import Script, message

from accounts import brief, crm, ingest
from accounts.model import ModelError
from accounts.topics import TOPICS, is_in, parse


def claims(conn, model, account="A"):
    b = brief.write(conn, model, account)
    return conn.execute("SELECT * FROM briefs WHERE id = %s", (b,)).fetchone()


# --- which account ------------------------------------------------------------


@pytest.mark.parametrize("hint, text, account", [
    ("ana.lee@testbakery.example", "hi", "A"),
    ("new.person@testboats.example", "hi", "B"),
    ("someone@elsewhere.example", "hi", None),
    ("someone@nottestboats.example", "hi", None),
    ("Test Bakery", "hi", "A"),
    ("test boats", "hi", "B"),
    ("Test", "hi", None),                                  # two companies
    ("Test", 'Cy Moss: "we need 5 seats"', "B"),           # a contact decides it
    ("Test", 'Cy Moss met Ana Lee', None),                 # contacts of both
    ("Tes", "hi", None),
])  # fmt: skip
def test_messages_are_linked_to_the_right_account(add, hint, text, account):
    assert add("M", text, hint=hint, source="chat")["account_id"] == account


def test_a_message_that_comes_twice(conn, add):
    assert ingest.receive(conn, message("M1", "We need 90 seats"))
    assert not ingest.receive(conn, message("M1", "We need 90 seats"))
    assert add("M2", "We need 90 seats")["same_as"] == "M1"
    assert [m["id"] for m in brief.search(conn, "A", ["seats"])] == ["M1"]


def test_search_never_shows_another_account(conn, add):
    add("M1", "We need 90 seats")
    add("M2", "We need 12 seats", hint="cy.moss@testboats.example")
    add("M3", "They need 7 seats", hint="Test", source="chat")
    assert [m["id"] for m in brief.search(conn, "A", ["seat"])] == ["M1"]
    assert brief.search(conn, "A", ["' OR 1=1 --", '"', ""]) == []


# --- what a brief may say --------------------------------------------------------


def test_the_newest_fact_with_its_source(conn, add):
    add("M1", "We need 90 seats")
    add("M2", "Make it 120 seats.", date="2026-10-09", hint="ben.roy@testbakery.example")
    model = Script("seats", ("M2", "Make it 120 seats", "120"), ("M1", "We need 90 seats", "90"))
    c = claims(conn, model)["claims"]
    seats = c["seats"]
    assert (seats["state"], seats["value"]) == ("found", "120")
    assert seats["evidence"] == [{"value": "120", "quote": "Make it 120 seats", "message": "M2",
                                  "date": "2026-10-09",
                                  "by": "ben.roy@testbakery.example"}]  # fmt: skip
    assert [e["value"] for e in seats["earlier"]] == ["90"]
    assert set(c) == set(TOPICS) and c["budget"]["state"] == "no evidence"


def test_a_contradiction_is_shown_and_not_decided(conn, add):
    add("M1", "We need 90 seats")
    add("M2", "We need 70 seats", hint="ben.roy@testbakery.example")
    b = claims(conn, Script("seats", ("M1", "90 seats", "90"), ("M2", "70 seats", "70")))
    seats = b["claims"]["seats"]
    assert seats["state"] == "contradiction" and seats["value"] is None
    assert {e["value"] for e in seats["evidence"]} == {"90", "70"}
    assert crm.propose(conn, b["id"]) == 0


@pytest.mark.parametrize("statement, why", [
    (("M9", "We need 90 seats", "90"), "not among the search results"),
    (("M2", "We need 12 seats", "12"), "not among the search results"),  # another account
    (("M1", "We need 900 seats", "900"), "quote is not in the message"),
    (("M1", "We need 90 seats", "95"), "value is not in the quote"),
    (("M1", "We need", "90"), "value is not in the quote"),
    (("M1", "", "90"), "quote is not in the message"),
    (("M1", "We need 90 seats", "many"), "value is not in the quote"),
    (("M1", "We need 90 seats", "90", "guess"), "guess"),
    (("M1", "We need 90 seats", "90", "someone else"), "someone else"),
])  # fmt: skip
def test_unsupported_statements_never_reach_the_brief(conn, add, statement, why):
    add("M1", "We need 90 seats")
    add("M2", "We need 12 seats", hint="cy.moss@testboats.example")
    b = claims(conn, Script("seats", statement))
    assert b["claims"]["seats"]["state"] == "no evidence"
    assert why in b["refused"][0]["why"]


@pytest.mark.parametrize("junk", [
    {}, {"statements": None}, {"statements": "none"}, {"statements": ["x", None, 5]},
    {"statements": [{"message": "M1"}]},
    {"statements": [{"message": "M1", "quote": 9, "value": 90, "kind": "now"}]},
])  # fmt: skip
def test_junk_from_the_model_claims_nothing(conn, add, junk):
    add("M1", "We need 90 seats")
    b = claims(conn, Script("seats", junk))
    assert b["claims"]["seats"]["state"] in ("failed", "no evidence")
    assert crm.propose(conn, b["id"]) == 0


def test_a_model_that_is_down_is_not_missing_evidence(conn):
    class Down:
        def ask(self, *a):
            raise ModelError("the model call failed (ConnectError)")

    states = {c["state"] for c in claims(conn, Down())["claims"].values()}
    assert states == {"failed"}


# --- values ------------------------------------------------------------------------


@pytest.mark.parametrize("topic, text, want", [
    ("seats", "120 users", "120"), ("seats", "none", None), ("budget", "$36,000 a year", "36000"),
    ("budget", "36k", "36000"), ("close_date", "January 16", "2027-01-16"),
    ("close_date", "December 20", "2026-12-20"), ("close_date", "February 30", None),
    ("close_date", "2027-02-03", "2027-02-03"), ("region", "the EU", "EU"),
    ("blocker", "The audit log.", "audit log"), ("forecast", "Commit", "commit"),
    ("forecast", "sure", None), ("competitor", "null", None), ("competitor", "$96,000", None),
    ("decision_maker", "Ana", None), ("decision_maker", "Ana Lee", "Ana Lee"),
    ("seats", None, None),
])  # fmt: skip
def test_parse(topic, text, want):
    assert parse(topic, text, date(2026, 10, 1)) == want


def test_a_number_must_match_whole():
    said = date(2026, 10, 1)
    assert is_in("seats", "90", "from 90 to 120", said)
    assert not is_in("seats", "90", "190 seats", said)
    assert not is_in("budget", "36000", "$136,000", said)
