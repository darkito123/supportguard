"""Thin FastAPI wrapper. All logic is in app/webhook.py, app/api.py and app/demo.py.

Run with:  WEBHOOK_SECRET=change-me uvicorn app.main:app --reload
Then open http://localhost:8000 for the demo page.
NOTE: this file needs `fastapi` installed (see requirements.txt).
"""
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse

from app.cases import cases_view, load_cases
from app.api import forget_thread, receive_and_triage
from app.company import overview
from app.db import connect, init_db
from app.demo import run_demo
from app.webhook import handle_webhook

app = FastAPI(title="SupportGuard")
STATIC = Path(__file__).resolve().parent / "static"

NO_SECRET = JSONResponse(
    {"error_code": "SERVER_MISCONFIGURED", "message": "WEBHOOK_SECRET is not set."},
    status_code=500,
)


def _open_db():
    conn = connect(os.environ.get("SUPPORTGUARD_DB", "supportguard.db"))
    init_db(conn)
    return conn


@app.post("/webhooks/tickets")
async def receive_ticket(request: Request) -> JSONResponse:
    secret = os.environ.get("WEBHOOK_SECRET")
    if not secret:
        return NO_SECRET
    raw_body = await request.body()  # raw bytes: the signature is computed over these
    conn = _open_db()
    try:
        status, body = handle_webhook(raw_body, request.headers.get("X-Signature"), conn, secret)
    finally:
        conn.close()
    return JSONResponse(body, status_code=status)


@app.post("/webhooks/tickets/triage")
async def receive_and_triage_ticket(request: Request) -> JSONResponse:
    """Same door as /webhooks/tickets, then the triage: the case file comes back in the response."""
    secret = os.environ.get("WEBHOOK_SECRET")
    if not secret:
        return NO_SECRET
    raw_body = await request.body()
    signature = request.headers.get("X-Signature")

    def work():
        # In its own thread: a language model can take a while, and the server must stay responsive.
        conn = _open_db()
        try:
            return receive_and_triage(raw_body, signature, conn, secret)
        finally:
            conn.close()

    status, body = await run_in_threadpool(work)
    return JSONResponse(body, status_code=status)


@app.post("/webhooks/tickets/forget")
async def forget_ticket_thread(request: Request) -> JSONResponse:
    """The sender deleted a conversation: forget it here too (signed like a ticket)."""
    secret = os.environ.get("WEBHOOK_SECRET")
    if not secret:
        return NO_SECRET
    raw_body = await request.body()
    conn = _open_db()
    try:
        status, body = forget_thread(raw_body, request.headers.get("X-Signature"), conn, secret)
    finally:
        conn.close()
    return JSONResponse(body, status_code=status)


# ---- demo page (local use only: the server signs the request for the browser) ----

@app.get("/", response_class=HTMLResponse)
def demo_page() -> HTMLResponse:
    return HTMLResponse((STATIC / "index.html").read_text(encoding="utf-8"))


@app.get("/api/cases")
def demo_cases() -> JSONResponse:
    """All 34 example cases with their plain-language explanation."""
    return JSONResponse(cases_view())


@app.get("/api/overview")
def demo_overview() -> JSONResponse:
    """The company profile, the manual and the live state, for the first two tabs."""
    conn = _open_db()
    try:
        return JSONResponse(overview(conn, load_cases()))
    finally:
        conn.close()


@app.post("/api/triage")
async def demo_triage(request: Request) -> JSONResponse:
    secret = os.environ.get("WEBHOOK_SECRET")
    if not secret:
        return NO_SECRET
    try:
        form = await request.json()
        if not isinstance(form, dict):
            raise ValueError("expected a JSON object")
    except ValueError:
        return JSONResponse({"error_code": "INVALID_JSON", "message": "Send a JSON object."}, status_code=400)
    conn = _open_db()
    try:
        status, body = run_demo(conn, secret, form)
    finally:
        conn.close()
    return JSONResponse(body, status_code=status)
