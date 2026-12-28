"""Proposed changes of the CRM record, and the only place that writes it."""

from importlib.resources import files

from psycopg import Connection, connect
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .topics import parse, same


class Refusal(Exception):
    pass


class Unknown(Exception):
    pass


def open_db(url: str) -> Connection:
    return connect(url, autocommit=True, row_factory=dict_row)


def create_tables(conn: Connection) -> None:
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(2)")
        conn.execute(files("accounts").joinpath("schema.sql").read_text())


def propose(conn: Connection, brief_id: int) -> int:
    """One pending update for every sourced fact that the CRM doesn't have. A contradiction
    or missing evidence proposes nothing. Returns how many are new."""
    b = conn.execute("SELECT * FROM briefs WHERE id = %s", (brief_id,)).fetchone()
    new = 0
    with conn.transaction():
        conn.execute("SELECT 1 FROM accounts WHERE id = %s FOR UPDATE", (b["account_id"],))
        for field, claim in b["claims"].items():
            old = conn.execute("SELECT value FROM crm WHERE account_id = %s AND field = %s",
                               (b["account_id"], field)).fetchone()  # fmt: skip
            old = old and old["value"]
            value = claim["value"] if claim["state"] == "found" else None
            pending = conn.execute(
                "SELECT * FROM updates WHERE account_id = %s AND field = %s AND status = 'pending'",
                (b["account_id"], field)).fetchone()  # fmt: skip
            if pending and value and same(field, pending["new_value"], value):
                continue
            if pending and claim["state"] != "failed":
                conn.execute(
                    "UPDATE updates SET status = 'replaced' WHERE id = %s", (pending["id"],)
                )
            if value is None or same(field, value, old) or _rejected(conn, b, field, claim):
                continue
            conn.execute(
                "INSERT INTO updates (account_id, field, brief_id, old_value, new_value, sources)"
                " VALUES (%s, %s, %s, %s, %s, %s)",
                (b["account_id"], field, brief_id, old, value, Jsonb(claim["evidence"])),
            )
            new += 1
    return new


def _rejected(conn, b: dict, field: str, claim: dict) -> bool:
    """A person said no to this value, and no newer message supports it."""
    last = conn.execute(
        "SELECT sources FROM updates WHERE account_id = %s AND field = %s AND status = 'rejected'"
        " AND lower(new_value) = lower(%s) ORDER BY id DESC LIMIT 1",
        (b["account_id"], field, claim["value"])).fetchone()  # fmt: skip
    return last is not None and claim["evidence"][0]["date"] <= last["sources"][0]["date"]


def decide(conn: Connection, update_id: int, by: str, approve: bool, value: str | None = None):
    """A person approves (perhaps with another value) or rejects. Writing the CRM, the audit
    row and the decision is one transaction, so it happens once or not at all."""
    if not by.strip():
        raise Refusal("a decision needs a name")
    with conn.transaction():
        u = conn.execute("SELECT * FROM updates WHERE id = %s FOR UPDATE", (update_id,)).fetchone()
        if u is None:
            raise Unknown(f"there is no update {update_id}")
        if u["status"] != "pending":
            raise Refusal(f"this update was already {u['status']}")
        if not approve:
            conn.execute("UPDATE updates SET status = 'rejected', decided_by = %s WHERE id = %s",
                         (by.strip(), update_id))  # fmt: skip
            return
        final = u["new_value"] if value is None else parse(u["field"], value)
        if final is None:
            raise Refusal(f"“{value}” is not a value for this field")
        now = conn.execute(
            "SELECT value FROM crm WHERE account_id = %s AND field = %s FOR UPDATE",
            (u["account_id"], u["field"])).fetchone()  # fmt: skip
        if (now and now["value"]) != u["old_value"]:
            raise Refusal("the CRM changed since this was proposed; write a new brief")
        conn.execute("UPDATE updates SET status = 'approved', decided_by = %s, written_value = %s"
                     " WHERE id = %s", (by.strip(), final, update_id))  # fmt: skip
        conn.execute("INSERT INTO crm VALUES (%s, %s, %s) ON CONFLICT (account_id, field)"
                     " DO UPDATE SET value = excluded.value",
                     (u["account_id"], u["field"], final))  # fmt: skip
        conn.execute(
            "INSERT INTO audit (idempotency_key, account_id, field, old_value, new_value,"
            " update_id, actor) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (f"update-{update_id}", u["account_id"], u["field"], u["old_value"], final, update_id,
             by.strip()))  # fmt: skip
