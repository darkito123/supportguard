"""Receive a signed ticket and return the case file in the same response.

This is the call a workflow tool (n8n, Zapier, a script) makes: send the ticket, get back what the
human agent needs. It uses the SAME door as `POST /webhooks/tickets` (signature, JSON, schema,
duplicate check, store) and then the SAME triage pipeline as the demo page. Nothing new is decided here.

Framework-independent, so it is tested with plain pytest. `app/main.py` only wraps it.

Responses:
  201  triaged: {ticket_id, status, action, reason, headline, case_file}
  200  DUPLICATE_EVENT: the event was already stored. The case file is returned again, so a retry by the
       caller gets the same answer (triage is a pure function of the stored ticket and its history)
  4xx  the door's own error body, unchanged (nothing is stored)
"""
import sqlite3
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from app.triage import triage_ticket
from app.webhook import handle_webhook


def receive_and_triage(raw_body: bytes, signature: Optional[str], conn: sqlite3.Connection, secret: str,
                       now: Optional[datetime] = None) -> Tuple[int, Dict[str, Any]]:
    status, body = handle_webhook(raw_body, signature, conn, secret)
    if status == 201:
        label = "triaged"
    elif status == 200 and body.get("error_code") == "DUPLICATE_EVENT" and body.get("ticket_id"):
        label = "already_received"
    else:
        return status, body
    result = triage_ticket(conn, body["ticket_id"], now=now)
    decision = result["decision"]
    return status, {
        "ticket_id": body["ticket_id"],
        "status": label,
        "action": decision["action"],
        "reason": decision["reason"],
        "headline": decision["headline"],
        "case_file": result["case_file"],
    }
