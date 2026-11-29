"""Framework-independent webhook handler.

All the logic lives here as a plain function so it can be tested without a web
server. `app/main.py` is only a thin FastAPI wrapper around it.

Order of checks (each one must pass before the next runs):
  1. signature  -> 401 INVALID_SIGNATURE   (verified on the raw bytes, before parsing)
  2. JSON       -> 400 INVALID_JSON
  3. schema     -> 422 MISSING_FIELD / INVALID_FIELD
  4. duplicate  -> 200 DUPLICATE_EVENT     (acknowledged, not stored again)
  5. store      -> 201 stored
Nothing is written to the database unless every check passes.
"""
import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from pydantic import ValidationError

from app.models import WebhookEvent
from app.security import verify

Response = Tuple[int, Dict[str, Any]]


def _error(status: int, code: str, message: str, **extra: Any) -> Response:
    return status, {"error_code": code, "message": message, **extra}


def handle_webhook(
    raw_body: bytes,
    signature_header: Optional[str],
    conn: sqlite3.Connection,
    secret: str,
) -> Response:
    # 1. Authenticity first: never parse data from an unverified sender.
    if not verify(secret, raw_body, signature_header):
        return _error(401, "INVALID_SIGNATURE", "Missing or invalid X-Signature header.")

    # 2. Well-formed JSON.
    try:
        payload = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _error(400, "INVALID_JSON", "Request body is not valid JSON.")

    # 3. Schema validation. Report the first problem by field path, e.g. "ticket.body".
    try:
        event = WebhookEvent.model_validate(payload)
    except ValidationError as exc:
        errors = exc.errors()
        first = errors[0]
        field = ".".join(str(part) for part in first["loc"])
        if first["type"] == "missing":
            return _error(
                422, "MISSING_FIELD", f"Required field '{field}' is missing.", missing_field=field
            )
        return _error(
            422, "INVALID_FIELD", f"Field '{field}' is invalid: {first['msg']}", field=field
        )

    # 4. Idempotency: the same event_id delivered twice is acknowledged once.
    already = conn.execute(
        "SELECT ticket_id FROM tickets WHERE event_id = ?", (event.event_id,)
    ).fetchone()
    if already:
        return 200, {
            "error_code": "DUPLICATE_EVENT",
            "message": "Event already processed.",
            "ticket_id": already["ticket_id"],
        }

    # 5. Store. The UNIQUE constraint on event_id also protects against two
    #    identical requests arriving at the same moment.
    t = event.ticket
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        with conn:  # one transaction: commit on success, roll back on error
            cur = conn.execute(
                "INSERT INTO tickets (event_id, customer_id, subject, body, customer_tier,"
                " channel, received_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (event.event_id, t.customer_id, t.subject, t.body, t.customer_tier, t.channel, now),
            )
            ticket_id = f"T-{10000 + cur.lastrowid}"
            conn.execute("UPDATE tickets SET ticket_id = ? WHERE id = ?", (ticket_id, cur.lastrowid))
    except sqlite3.IntegrityError:
        return 200, {"error_code": "DUPLICATE_EVENT", "message": "Event already processed."}

    return 201, {"ticket_id": ticket_id, "status": "received"}
