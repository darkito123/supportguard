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
import json
import re
import sqlite3
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from app.triage import triage_ticket
from app.ollama_model import model_from_env
from app.security import verify
from app.webhook import handle_webhook


def _agent_note(raw_body: bytes) -> Optional[str]:
    """The optional wording request of a re-draft. The body already passed the signature and schema checks."""
    try:
        note = json.loads(raw_body)["ticket"].get("agent_note")
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return note.strip() or None if isinstance(note, str) else None


def receive_and_triage(raw_body: bytes, signature: Optional[str], conn: sqlite3.Connection, secret: str,
                       now: Optional[datetime] = None) -> Tuple[int, Dict[str, Any]]:
    status, body = handle_webhook(raw_body, signature, conn, secret)
    if status == 201:
        label = "triaged"
    elif status == 200 and body.get("error_code") == "DUPLICATE_EVENT" and body.get("ticket_id"):
        label = "already_received"
    else:
        return status, body
    result = triage_ticket(conn, body["ticket_id"], now=now, model=model_from_env(), note=_agent_note(raw_body))
    decision = result["decision"]
    return status, {
        "ticket_id": body["ticket_id"],
        "status": label,
        "action": decision["action"],
        "reason": decision["reason"],
        "headline": decision["headline"],
        "case_file": result["case_file"],
    }


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def forget_thread(raw_body: bytes, signature: Optional[str], conn: sqlite3.Connection,
                  secret: str) -> Tuple[int, Dict[str, Any]]:
    """Delete every stored message of one conversation (a "thread": see diagnostics.sql). Signed like a ticket.

    The sender is saying "this conversation was deleted on my side": without this, a deleted conversation would
    keep counting as a repeat contact for the same customer. Older Orbitly follow-ups were stored as
    "orbitly-report-7-r1"; those are matched too, but only for threads named like Orbitly's."""
    if not verify(secret, raw_body, signature):
        return 401, {"error_code": "INVALID_SIGNATURE", "message": "Missing or invalid X-Signature header."}
    try:
        thread = json.loads(raw_body)["thread"]
    except (ValueError, KeyError, TypeError):
        return 400, {"error_code": "INVALID_JSON", "message": 'Expected {"thread": "..."}.'}
    if not isinstance(thread, str) or not thread or len(thread) > 100 or "~" in thread:
        return 422, {"error_code": "INVALID_FIELD", "message": "Field 'thread' is invalid."}
    clauses, params = ["event_id = ?", "event_id LIKE ? ESCAPE '\\'"], [thread, _like_escape(thread) + "~%"]
    if re.fullmatch(r"orbitly-report-\d+", thread):           # no wildcard characters possible in this name
        clauses.append("event_id GLOB ?")
        params.append(thread + "-r[0-9]*")
    cursor = conn.execute("DELETE FROM tickets WHERE " + " OR ".join(clauses), params)
    conn.commit()
    return 200, {"status": "forgotten", "deleted": cursor.rowcount}
