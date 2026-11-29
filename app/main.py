"""Thin FastAPI wrapper. All logic is in app/webhook.py.

Run with:  WEBHOOK_SECRET=change-me uvicorn app.main:app --reload
NOTE: this file needs `fastapi` installed (see requirements.txt).
"""
import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.db import connect, init_db
from app.webhook import handle_webhook

app = FastAPI(title="SupportGuard")


@app.post("/webhooks/tickets")
async def receive_ticket(request: Request) -> JSONResponse:
    secret = os.environ.get("WEBHOOK_SECRET")
    if not secret:
        return JSONResponse(
            {"error_code": "SERVER_MISCONFIGURED", "message": "WEBHOOK_SECRET is not set."},
            status_code=500,
        )
    raw_body = await request.body()  # raw bytes: the signature is computed over these
    conn = connect(os.environ.get("SUPPORTGUARD_DB", "supportguard.db"))
    try:
        init_db(conn)
        status, body = handle_webhook(raw_body, request.headers.get("X-Signature"), conn, secret)
    finally:
        conn.close()
    return JSONResponse(body, status_code=status)
