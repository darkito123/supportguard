"""Backend of the demo page: take what the form sent, push it through the REAL pipeline.

The demo does not shortcut anything. It builds the same signed webhook request that any
client would send, hands it to `handle_webhook` (signature, JSON, schema, duplicate check,
store), and then runs the triage on the stored ticket.

Framework-independent (no FastAPI here), so it can be tested with plain pytest.
"""
import json
import re
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from app.cases import apply_setup, compare_with_key, find_case
from app.security import sign
from app.triage import triage_ticket
from app.webhook import handle_webhook


def _no_check(note: str) -> Dict[str, Any]:
    return {"available": False, "passed": None, "items": [], "note": note}


NO_KEY = _no_check("Your own ticket has no answer key, so there is nothing to compare with.")
EDITED = _no_check("You changed the example, so its answer key no longer applies.")
REJECTED = _no_check("The request never got past the door, so there is no decision to compare.")


def _count_tickets(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]


def run_payload_fault(conn: sqlite3.Connection, secret: str, case: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """Send one of the broken requests from the eval file to the door, and compare with the key.

    The request comes from the case file on the server, never from the browser. Each run gets a
    fresh event ID, otherwise a second run of the duplicate case would find the first
    copy already stored from the previous run and the "first delivery" would be a duplicate.
    """
    spec = case["input"]
    unique = uuid.uuid4().hex[:8]
    text = re.sub(r'("event_id"\s*:\s*")([^"]+)(")',
                  lambda m: f"{m.group(1)}{m.group(2)}-{unique}{m.group(3)}", spec["raw_payload"], count=1)
    raw = text.encode("utf-8")
    signed = bool(spec.get("signed"))
    signature = sign(secret, raw) if signed else None  # unsigned on purpose when the case says so

    steps = []
    last_status, last_body, last_stored = 0, {}, 0
    sends = 2 if spec.get("send_twice") else 1
    for n in range(sends):
        before = _count_tickets(conn)
        last_status, last_body = handle_webhook(raw, signature, conn, secret)
        last_stored = _count_tickets(conn) - before
        accepted = last_status in (200, 201)
        label = "Send the request" if n == 0 else "Send the very same request again"
        steps.append({
            "id": f"send_{n + 1}", "name": label,
            "status": "done" if accepted else "failed",
            "summary": f"HTTP {last_status} {last_body.get('error_code') or 'stored'}"
                       f" - {last_stored} ticket(s) stored by this request",
            "details": {
                "request body": text,
                "signature sent": signature if signature else "none (left out on purpose)",
                "http status": last_status,
                "error code": last_body.get("error_code"),
                "message": last_body.get("message"),
            },
        })

    expected = case["expected"]
    items = [
        {"label": "HTTP status", "expected": expected.get("http_status"), "actual": last_status},
        {"label": "Error code", "expected": expected.get("error_code"), "actual": last_body.get("error_code")},
    ]
    if expected.get("missing_field"):
        items.append({"label": "Missing field named", "expected": expected["missing_field"],
                      "actual": last_body.get("missing_field")})
    if expected.get("db_write") is False:
        items.append({"label": "Tickets stored by the last request", "expected": 0, "actual": last_stored})
    for item in items:
        item["ok"] = item["expected"] == item["actual"]
    passed = all(item["ok"] for item in items)

    headline = f"The door answered HTTP {last_status} {last_body.get('error_code') or ''}".strip()
    return 200, {
        "ticket_id": None,
        "steps": steps,
        "decision": {"action": "reject_payload", "reason": last_body.get("error_code"),
                     "headline": headline + (". This matches the answer key." if passed
                                             else ". This does NOT match the answer key.")},
        "check": {"available": True, "passed": passed, "items": items},
    }


def run_demo(
    conn: sqlite3.Connection,
    secret: str,
    form: Dict[str, Any],
    now: Optional[datetime] = None,
) -> Tuple[int, Dict[str, Any]]:
    customer_id = (form.get("customer_id") or "").strip() or None

    # An example case may need background state (an open incident, earlier contacts).
    case_id = form.get("case_id")
    if case_id:
        case = find_case(case_id)
        if case is not None and case["category"] == "payload_fault":
            return run_payload_fault(conn, secret, case)
        if case is not None:
            forced_customer = apply_setup(conn, case.get("setup"), now=now)
            customer_id = forced_customer or customer_id

    ticket = {k: form[k] for k in ("subject", "body", "customer_tier", "channel") if k in form}
    if customer_id:
        ticket["customer_id"] = customer_id
    event = {"event_id": f"demo_{uuid.uuid4().hex[:12]}", "ticket": ticket}

    # Same path as any external client: raw bytes, signed, checked.
    raw = json.dumps(event).encode("utf-8")
    status, body = handle_webhook(raw, sign(secret, raw), conn, secret)

    if status != 201:
        message = f"HTTP {status} {body.get('error_code')}: {body.get('message')}"
        # A rejected payload stops at the door: no later stage runs.
        steps = [{"id": "receive", "name": "Receive and verify", "status": "failed",
                  "summary": message, "details": body}]
        return 200, {
            "ticket_id": None,
            "steps": steps,
            "decision": {"action": "reject_payload", "reason": body.get("error_code"),
                         "headline": "Rejected at the door: " + message},
            "check": REJECTED,
        }

    result = triage_ticket(conn, body["ticket_id"], now=now)
    receive = {
        "id": "receive", "name": "Receive and verify", "status": "done",
        "summary": f"Signature valid, format valid, stored as {body['ticket_id']} (HTTP {status})",
        "details": {"ticket": body["ticket_id"], "http status": status},
    }
    result["steps"].insert(0, receive)
    case = find_case(case_id) if case_id else None
    if case is None:
        result["check"] = NO_KEY
    elif any(form.get(k) != case["input"][k] for k in ("subject", "body", "customer_tier")):
        result["check"] = EDITED
    else:
        result["check"] = compare_with_key(case, result["decision"], result.get("case_file"))
    return 200, result
