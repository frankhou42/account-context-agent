"""The HTTP service behind the review page.

uvicorn accounts.api:create_app --factory
"""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

from . import brief, crm
from .model import Ollama
from .topics import FORECASTS, LABELS

CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src data:; connect-src 'self';"
    " base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class Decision(BaseModel):
    decision: Literal["approve", "reject"]
    by: Annotated[str, Field(min_length=1, max_length=80, pattern=r"\S")]
    value: Annotated[str, Field(max_length=80)] | None = None


def create_app(database_url: str | None = None, model=None) -> FastAPI:
    url = database_url or os.environ["DATABASE_URL"]

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        kwargs = {"row_factory": dict_row, "autocommit": True}
        with ConnectionPool(url, min_size=1, max_size=8, kwargs=kwargs) as pool:
            with pool.connection() as conn:
                crm.create_tables(conn)
            app.state.pool = pool
            yield

    app = FastAPI(title="Account context agent", lifespan=lifespan)
    for error, status in ((crm.Refusal, 409), (crm.Unknown, 404)):

        def handler(_request, exc, status=status):
            return JSONResponse({"error": str(exc)}, status)

        app.add_exception_handler(error, handler)

    @app.get("/api/accounts")
    def accounts():
        with app.state.pool.connection() as conn:
            return conn.execute("""
                SELECT a.id, a.name, (SELECT count(*) FROM updates u WHERE u.account_id = a.id
                                      AND u.status = 'pending') AS pending,
                       EXISTS (SELECT 1 FROM briefs b WHERE b.account_id = a.id) AS brief
                FROM accounts a ORDER BY pending DESC, a.name""").fetchall()

    @app.get("/api/accounts/{account_id}")
    def account(account_id: str):
        with app.state.pool.connection() as conn:
            a = conn.execute("SELECT * FROM accounts WHERE id = %s", (account_id,)).fetchone()
            if a is None:
                raise crm.Unknown(f"there is no account {account_id}")

            def of(sql):
                return conn.execute(sql, (account_id,)).fetchall()

            briefs = of("SELECT * FROM briefs WHERE account_id = %s ORDER BY id DESC LIMIT 1")
            return {
                **a, "labels": LABELS, "forecasts": FORECASTS,
                "crm": {r["field"]: r["value"]
                        for r in of("SELECT * FROM crm WHERE account_id = %s")},
                "brief": briefs[0] if briefs else None,
                "updates": of("SELECT * FROM updates WHERE account_id = %s AND status = 'pending'"
                              " ORDER BY id"),
                "audit": of("SELECT * FROM audit WHERE account_id = %s ORDER BY id DESC"),
                "messages": of("SELECT id, source, date, author, text FROM messages"
                               " WHERE account_id = %s ORDER BY date, id"),
            }  # fmt: skip

    @app.get("/api/unlinked")
    def unlinked():
        """Messages that nobody will see in a brief until a person says whose they are."""
        with app.state.pool.connection() as conn:
            return conn.execute("SELECT id, date, hint, text, link_reason FROM messages"
                                " WHERE account_id IS NULL ORDER BY date").fetchall()  # fmt: skip

    @app.post("/api/accounts/{account_id}/brief")
    def write_brief(account_id: str):
        """Takes two to three minutes with a local model."""
        with app.state.pool.connection() as conn:
            if not conn.execute("SELECT 1 FROM accounts WHERE id = %s", (account_id,)).fetchone():
                raise crm.Unknown(f"there is no account {account_id}")
            new = brief.write(conn, model or Ollama(), account_id)
            return {"brief": new, "proposed": crm.propose(conn, new)}

    @app.post("/api/updates/{update_id}")
    def decide(update_id: int, body: Decision):
        with app.state.pool.connection() as conn:
            crm.decide(conn, update_id, body.by, body.decision == "approve", body.value)
        return {"ok": True}

    @app.middleware("http")
    async def headers(request: Request, call_next):
        # Messages are other people's text. Nothing in them may run on the page.
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    web = Path(os.environ.get("WEB_DIR", "web/dist"))
    if web.is_dir():
        app.mount("/", StaticFiles(directory=web, html=True))
    return app
