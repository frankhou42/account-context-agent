from datetime import date

import pytest
from conftest import Script, message

from accounts import brief, crm, ingest
from accounts.model import ModelError
from accounts.search import by_meaning, search, split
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
    ("Test Bak", "hi", None),
])  # fmt: skip
def test_messages_are_linked_to_the_right_account(add, hint, text, account):
    assert add("M", text, hint=hint, source="chat")["account_id"] == account


def texts(conn, words, examples=(), account="A"):
    model = Script("seats")
    return [s["text"] for s in search(conn, model, account, list(words), list(examples))]


def test_a_message_that_comes_twice(conn, add):
    assert ingest.receive(conn, message("M1", "We need 90 seats"))
    assert not ingest.receive(conn, message("M1", "We need 90 seats"))
    assert add("M2", "We need 90 seats")["same_as"] == "M1"
    (found,) = search(conn, Script("seats"), "A", ["seats"], [])
    assert found["message_id"] == "M1"


def test_search_never_shows_another_account(conn, add):
    add("M1", "We need 90 seats")
    add("M2", "We need 12 seats", hint="cy.moss@testboats.example")
    add("M3", "They need 7 seats", hint="Test", source="chat")
    assert texts(conn, ["seat"], account="B") == ["We need 12 seats"]  # now it can be found
    assert texts(conn, ["seat"]) == ["We need 90 seats"]
    assert texts(conn, [], ["We need seats"]) == ["We need 90 seats"]
    assert texts(conn, ["' OR 1=1 --", '"', ""]) == []


def test_search_by_meaning(conn, add):
    add("M1", "Printing works. We need ninety seats.")
    assert by_meaning(conn, Script("seats"), "A", ["We need seats."]) == []  # not split yet
    assert texts(conn, [], ["We need seats."]) == ["Printing works.", "We need ninety seats."]
    assert by_meaning(conn, Script("seats"), "A", ["We need seats."])[0] == "We need ninety seats."
    add("M2", "We need seats.")  # arrives after the first search
    assert "We need seats." in texts(conn, [], ["We need seats."])


def test_of_a_repeated_sentence_the_newest_counts(conn, add):
    add("M1", "We need 90 seats.")
    add("M2", "We need 120 seats.", date="2026-10-05")
    add("M3", "We need 90 seats. Thanks!", date="2026-10-09")
    model = Script("seats", ("90 seats", "90"), ("120 seats", "120"))
    seats = claims(conn, model)["claims"]["seats"]
    assert (seats["value"], seats["evidence"][0]["message"]) == ("90", "M3")


def test_messages_are_split_into_sentences():
    assert split('Notes, Sam with Ana Lee. Ana: "We need 5 seats." Ana: "Bye!"') == [
        "Notes, Sam with Ana Lee.", 'Ana: "We need 5 seats."', 'Ana: "Bye!"']  # fmt: skip
    assert split("It costs $3.50 a day. ") == ["It costs $3.50 a day."]
    assert split("... !") == []


def test_no_sentence_is_read_twice_for_one_brief(conn, add):
    for i in range(20):
        add(f"M{i}", f"Seats are nice, part {i}")
    model = Script("seats")
    assert claims(conn, model)["claims"]["seats"]["state"] == "no evidence"
    assert len(model.seen) == len(set(model.seen)) == 20  # the second search shows the rest


def test_the_second_search_finds_what_replaced_the_first_answer(conn, add):
    """No search word is in the sentence with the new name. It stands next to the old name."""
    add("M1", "They try Oldname this month.")
    add("M2", "Thanks for the call. Oldname is out. Only Newname is left. Bye!", date="2026-10-09")
    model = Script("competitor", ("try Oldname", "Oldname"), ("is out", "Oldname", {"over": True}),
                   ("Only Newname", "Newname"), words=["month"])  # fmt: skip
    b = claims(conn, model)
    c = b["claims"]["competitor"]
    assert (c["value"], c["evidence"][0]["message"]) == ("Newname", "M2")
    assert [e["value"] for e in c["earlier"]] == ["Oldname"]
    assert not any("Bye" in s for s in model.seen)


# --- what a brief may say --------------------------------------------------------


def test_the_newest_fact_with_its_source(conn, add):
    add("M1", "We need 90 seats")
    add("M2", "Make it 120 seats.", date="2026-10-09", hint="ben.roy@testbakery.example")
    model = Script("seats", ("120 seats", "120"), ("90 seats", "90"))
    c = claims(conn, model)["claims"]
    seats = c["seats"]
    assert (seats["state"], seats["value"]) == ("found", "120")
    assert seats["evidence"] == [{"value": "120", "quote": "Make it 120 seats.", "message": "M2",
                                  "date": "2026-10-09",
                                  "by": "ben.roy@testbakery.example"}]  # fmt: skip
    assert [e["value"] for e in seats["earlier"]] == ["90"]
    assert set(c) == set(TOPICS) and c["budget"]["state"] == "no evidence"


def test_a_contradiction_is_shown_and_not_decided(conn, add):
    add("M1", "We need 90 seats")
    add("M2", "We need 70 seats", hint="ben.roy@testbakery.example")
    b = claims(conn, Script("seats", ("90 seats", "90"), ("70 seats", "70")))
    seats = b["claims"]["seats"]
    assert seats["state"] == "contradiction" and seats["value"] is None
    assert {e["value"] for e in seats["evidence"]} == {"90", "70"}
    assert crm.propose(conn, b["id"]) == 0


@pytest.mark.parametrize("value, how, why", [
    ("95", {}, "not in the sentence"),
    ("9", {}, "not in the sentence"),
    ("many", {}, "not in the sentence"),
    ("", {}, "not in the sentence"),
    (None, {}, "not in the sentence"),
    ("12", {}, "not in the sentence"),  # what another account said
    ("90", {"guess": True}, "guess"),
    ("90", {"guess": None}, "guess"),
    ("90", {"other_customer": True}, "another customer"),
    ("90", {"other_customer": "yes"}, "another customer"),
    ("90", {"over": True}, "over"),
    ("90", {"over": "no idea"}, "over"),
])  # fmt: skip
def test_unsupported_statements_never_reach_the_brief(conn, add, value, how, why):
    add("M1", "We need 90 seats")
    add("M2", "We need 12 seats", hint="cy.moss@testboats.example")
    b = claims(conn, Script("seats", ("We need", value, how)))
    assert b["claims"]["seats"]["state"] == "no evidence"
    assert why in b["refused"][0]["why"]
    assert crm.propose(conn, b["id"]) == 0


@pytest.mark.parametrize("junk", [
    {}, {"about": None}, {"about": ["seats"]}, {"about": "budget"}, {"about": "Seats please"},
])  # fmt: skip
def test_junk_from_the_model_claims_nothing(conn, add, junk):
    add("M1", "We need 90 seats")
    b = claims(conn, Script("seats", ("We need", "90"), junk=junk))
    assert b["claims"]["seats"]["state"] in ("failed", "no evidence")
    assert crm.propose(conn, b["id"]) == 0


def test_a_model_that_is_down_is_not_missing_evidence(conn):
    class Down:
        def ask(self, *a):
            raise ModelError("the model call failed (ConnectError)")

    states = {c["state"] for c in claims(conn, Down())["claims"].values()}
    assert states == {"failed"}


def test_a_stopped_deal_is_an_answer_and_not_outdated(conn, add):
    add("M1", "The project is frozen until May.")
    model = Script("forecast", ("frozen", "omitted", {"over": True}), words=["project"])
    assert claims(conn, model)["claims"]["forecast"]["value"] == "omitted"


def test_the_model_reads_what_was_said_and_the_brief_shows_who_said_it(conn, add):
    add("M1", 'Notes of Tuesday: "We need 90 seats." Thanks!')
    model = Script("seats", ("90 seats", "90"))
    seats = claims(conn, model)["claims"]["seats"]
    assert seats["evidence"][0]["quote"] == 'Notes of Tuesday: "We need 90 seats."'
    assert any('Sentence: "We need 90 seats."' in s for s in model.seen)
    assert brief.said("Deadline: March 3") == "Deadline: March 3"


# --- values ------------------------------------------------------------------------


@pytest.mark.parametrize("topic, text, want", [
    ("seats", "120 users", "120"), ("seats", "none", None), ("budget", "$36,000 a year", "36000"),
    ("budget", "36k", "36000"), ("close_date", "January 16", "2027-01-16"),
    ("close_date", "December 20", "2026-12-20"), ("close_date", "February 30", None),
    ("close_date", "2027-02-03", "2027-02-03"), ("region", "the EU", "EU"),
    ("blocker", "The audit log.", "audit log"), ("forecast", "Commit", "commit"),
    ("forecast", "sure", None), ("competitor", "null", None), ("competitor", "$96,000", None),
    ("decision_maker", "Ana", None), ("decision_maker", "Ana Lee", "Ana Lee"),
    ("seats", None, None), ("decision_maker", "Sam with Ana Lee", None),
    ("decision_maker", "Ana de la Cruz", "Ana de la Cruz"), ("competitor", "A, B", None),
    ("competitor", "Bank of Boats", "Bank of Boats"),
    ("blocker", "we can't go on without the audit log", None), ("region", "Not specified", None),
])  # fmt: skip
def test_parse(topic, text, want):
    assert parse(topic, text, date(2026, 10, 1)) == want


def test_a_number_must_match_whole():
    said = date(2026, 10, 1)
    assert is_in("seats", "90", "from 90 to 120", said)
    assert not is_in("seats", "90", "190 seats", said)
    assert not is_in("budget", "36000", "$136,000", said)
