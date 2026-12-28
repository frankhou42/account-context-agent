"""Brings accounts, contacts and messages into PostgreSQL, and finds out which account a
message is about. A message that could be about two companies is linked to neither."""

import json
from pathlib import Path

from psycopg import Connection


def rows(folder: Path, name: str) -> list[dict]:
    return [json.loads(line) for line in (folder / f"{name}.jsonl").read_text().splitlines()]


def load_accounts(conn: Connection, crm: list[dict], contacts: list[dict]) -> None:
    with conn.transaction():
        for a in crm:
            conn.execute("INSERT INTO accounts VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                         (a["account_id"], a["name"], a["domain"]))  # fmt: skip
            for field, value in a.items():
                if field not in ("account_id", "name", "domain"):
                    value = None if value is None else str(value)
                    conn.execute("INSERT INTO crm VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                                 (a["account_id"], field, value))  # fmt: skip
        for c in contacts:
            conn.execute("INSERT INTO contacts VALUES (%(email)s, %(name)s, %(account_id)s)"
                         " ON CONFLICT DO NOTHING", c)  # fmt: skip


def receive(conn: Connection, m: dict) -> bool:
    """Stores one message. False if this ID was here before."""
    account, contact, reason = link(conn, m)
    with conn.transaction():
        # One message at a time, so that two copies can't both become the original.
        conn.execute("SELECT pg_advisory_xact_lock(1)")
        first = conn.execute(
            "SELECT id FROM messages WHERE source = %(source)s AND date = %(date)s"
            " AND text = %(text)s AND hint = %(account_hint)s AND same_as IS NULL"
            " AND id <> %(id)s", m
        ).fetchone()  # fmt: skip
        new = conn.execute(
            "INSERT INTO messages (id, source, date, author, hint, text, account_id, contact,"
            " link_reason, same_as) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT DO NOTHING RETURNING 1",
            (m["id"], m["source"], m["date"], m["author"], m["account_hint"], m["text"], account,
             contact, reason, first and first["id"]),
        ).fetchone()  # fmt: skip
    return new is not None


def link(conn: Connection, m: dict) -> tuple[str | None, str | None, str]:
    hint = m["account_hint"].strip()
    if "@" in hint:
        email = hint.lower()
        if c := conn.execute("SELECT * FROM contacts WHERE email = %s", (email,)).fetchone():
            return c["account_id"], c["email"], "the mail address of a contact"
        domain = email.rpartition("@")[2]
        a = conn.execute("SELECT id FROM accounts WHERE domain = %s", (domain,)).fetchone()
        return (a["id"], None, "the mail domain") if a else (None, None, "an unknown mail domain")
    # Names are compared as whole words: "Ironbark" isn't in "Ironbarking Ltd".
    names = conn.execute("SELECT id, name FROM accounts").fetchall()
    near = [a for a in names if f"{a['name']} ".casefold().startswith(f"{hint} ".casefold())]
    exact = [a for a in near if a["name"].casefold() == hint.casefold()]
    people = conn.execute(
        "SELECT * FROM contacts WHERE strpos(%s, name) > 0", (m["text"],)
    ).fetchall()
    if exact or len(near) == 1:
        found, reason = (exact or near)[0]["id"], "the company name"
    else:
        accounts = {p["account_id"] for p in people} & {a["id"] for a in near}
        if len(accounts) != 1:
            why = "several companies have this name" if near else "an unknown company name"
            return None, None, why
        found, reason = accounts.pop(), "a contact who is named in the message"
    contact = next((p["email"] for p in people if p["account_id"] == found), None)
    return found, contact, reason
