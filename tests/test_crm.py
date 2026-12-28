import threading

import psycopg
import pytest
from conftest import Script
from fastapi.testclient import TestClient

from accounts import brief, crm
from accounts.api import create_app
from accounts.crm import Refusal, Unknown


def value(conn, field="seats", account="A"):
    return conn.execute("SELECT value FROM crm WHERE account_id = %s AND field = %s",
                        (account, field)).fetchone()["value"]  # fmt: skip


def audit(conn):
    return conn.execute("SELECT * FROM audit ORDER BY id").fetchall()


@pytest.fixture
def proposed(conn, add):
    """An update from 50 to 90 seats that waits for a person. Returns its ID."""
    add("M1", "We need 90 seats")
    b = brief.write(conn, Script("seats", ("We need 90 seats", "90")), "A")
    assert crm.propose(conn, b) == 1
    return conn.execute("SELECT id FROM updates").fetchone()["id"]


def again(conn, *statement):
    b = brief.write(conn, Script("seats", statement), "A")
    return crm.propose(conn, b)


def test_nothing_is_written_before_a_person_approves(conn, proposed):
    assert value(conn) == "50" and audit(conn) == []


def test_an_approved_update_is_written_once(conn, proposed):
    crm.decide(conn, proposed, "Ana", True)
    with pytest.raises(Refusal, match="already approved"):
        crm.decide(conn, proposed, "Ana", True)
    assert value(conn) == "90" and value(conn, account="B") == "9"
    (a,) = audit(conn)
    assert (a["old_value"], a["new_value"], a["actor"]) == ("50", "90", "Ana")


def test_many_clicks_at_once_write_once(url, conn, proposed):
    barrier, results = threading.Barrier(8), []

    def go():
        with crm.open_db(url) as c:
            barrier.wait()
            try:
                crm.decide(c, proposed, "Ana", True)
                results.append("ok")
            except Refusal:
                results.append("refused")

    threads = [threading.Thread(target=go) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["ok"] + ["refused"] * 7 and len(audit(conn)) == 1


def test_a_rejected_update_is_never_written_or_proposed_again(conn, add, proposed):
    crm.decide(conn, proposed, "Ana", False)
    with pytest.raises(Refusal):
        crm.decide(conn, proposed, "Ana", True)
    assert again(conn, "We need 90 seats", "90") == 0
    assert value(conn) == "50" and audit(conn) == []
    add("M2", "Yes, 90 seats it is.", date="2026-11-01")  # new evidence is a new question
    assert again(conn, "90 seats", "90") == 1


def test_an_edited_value_is_checked_and_recorded(conn, proposed):
    for bad in ("many", "", "0"):
        with pytest.raises(Refusal):
            crm.decide(conn, proposed, "Ana", True, bad)
    assert value(conn) == "50"
    crm.decide(conn, proposed, "Ana", True, "95 seats")
    assert value(conn) == "95" and audit(conn)[0]["new_value"] == "95"


def test_an_outdated_proposal_does_not_overwrite_a_newer_value(conn, proposed):
    conn.execute("UPDATE crm SET value = '60' WHERE account_id = 'A' AND field = 'seats'")
    with pytest.raises(Refusal, match="CRM changed"):
        crm.decide(conn, proposed, "Ana", True)
    assert value(conn) == "60" and audit(conn) == []
    status = conn.execute("SELECT status FROM updates").fetchone()["status"]
    assert status == "pending"


def test_a_second_brief_replaces_or_keeps_the_proposal(conn, add, proposed):
    assert again(conn, "We need 90 seats", "90") == 0
    add("M2", "Now 120 seats", date="2026-11-01")
    assert again(conn, "Now 120 seats", "120") == 1
    with pytest.raises(Refusal, match="replaced"):
        crm.decide(conn, proposed, "Ana", True)


def test_a_model_that_fails_does_not_remove_a_proposal(conn, proposed):
    b = brief.write(conn, Script("seats", junk={}), "A")
    conn.execute("UPDATE briefs SET claims = jsonb_set(claims, '{seats,state}', '\"failed\"')"
                 " WHERE id = %s", (b,))  # fmt: skip
    assert crm.propose(conn, b) == 0
    crm.decide(conn, proposed, "Ana", True)
    assert value(conn) == "90"


def test_a_fact_that_the_crm_has_already_is_not_proposed(conn, add):
    add("M1", "We need 50 seats")
    assert again(conn, "50 seats", "50") == 0


def test_decisions_need_a_name_and_an_update(conn, proposed):
    with pytest.raises(Refusal):
        crm.decide(conn, proposed, "  ", True)
    with pytest.raises(Unknown):
        crm.decide(conn, 999, "Ana", True)


def test_the_audit_can_not_be_changed(conn, proposed):
    crm.decide(conn, proposed, "Ana", True)
    for sql in ("UPDATE audit SET actor = 'x'", "DELETE FROM audit"):
        with pytest.raises(psycopg.errors.RaiseException):
            conn.execute(sql)


def test_over_http(url, conn, add):
    """Messages in, a brief with its source, one approved update written once."""
    add("M1", "We need 90 seats <script>alert(1)</script>")
    model = Script("seats", ("We need 90 seats", "90"))
    with TestClient(create_app(url, model)) as web:
        assert web.post("/api/accounts/A/brief").json()["proposed"] == 1
        page = web.get("/api/accounts/A")
        assert "script-src 'self'" in page.headers["content-security-policy"]
        a = page.json()
        assert a["brief"]["claims"]["seats"]["evidence"][0]["message"] == "M1"
        (u,) = a["updates"]
        for bad in ({"decision": "approve", "by": " "}, {"decision": "maybe", "by": "Ana"}):
            assert web.post(f"/api/updates/{u['id']}", json=bad).status_code == 422
        yes = {"decision": "approve", "by": "Ana"}
        assert web.post(f"/api/updates/{u['id']}", json=yes).status_code == 200
        assert web.post(f"/api/updates/{u['id']}", json=yes).status_code == 409
        assert web.get("/api/accounts/A").json()["crm"]["seats"] == "90"
        assert web.get("/api/accounts/Z").status_code == 404
        assert web.post("/api/accounts/Z/brief").status_code == 404
    assert len(audit(conn)) == 1
