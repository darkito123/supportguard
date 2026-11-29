"""Tests for the webhook handler. They mirror the four payload_fault eval cases
(PF-01..PF-04) and add the checks around them (order of checks, enum errors)."""
import json

import pytest

from app.db import connect, init_db
from app.security import sign
from app.webhook import handle_webhook

SECRET = "test-secret"

VALID = {
    "event_id": "evt_1",
    "ticket": {
        "subject": "Export",
        "body": "How do I export to CSV?",
        "customer_tier": "starter",
        "channel": "chat",
    },
}


@pytest.fixture()
def conn():
    c = connect(":memory:")
    init_db(c)
    yield c
    c.close()


def send(conn, raw, signed=True):
    if isinstance(raw, dict):
        raw = json.dumps(raw).encode()
    elif isinstance(raw, str):
        raw = raw.encode()
    header = sign(SECRET, raw) if signed else None
    return handle_webhook(raw, header, conn, SECRET)


def rows(conn):
    return conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]


def test_valid_ticket_is_stored(conn):
    status, body = send(conn, VALID)
    assert status == 201
    assert body["ticket_id"] == "T-10001"
    assert rows(conn) == 1


def test_missing_signature_is_401_and_writes_nothing(conn):  # PF-03
    status, body = send(conn, VALID, signed=False)
    assert (status, body["error_code"]) == (401, "INVALID_SIGNATURE")
    assert rows(conn) == 0


def test_wrong_signature_is_401(conn):
    raw = json.dumps(VALID).encode()
    status, body = handle_webhook(raw, "sha256=" + "0" * 64, conn, SECRET)
    assert (status, body["error_code"]) == (401, "INVALID_SIGNATURE")


def test_signature_is_checked_before_json_is_parsed(conn):
    # Broken JSON from an unsigned sender must be 401, not 400: do not even parse it.
    status, body = send(conn, '{"event_id": "x", ', signed=False)
    assert (status, body["error_code"]) == (401, "INVALID_SIGNATURE")


def test_truncated_json_is_400(conn):  # PF-01
    status, body = send(conn, '{"event_id": "evt_001", "ticket": {"subject": "Hi", "body": ')
    assert (status, body["error_code"]) == (400, "INVALID_JSON")
    assert rows(conn) == 0


def test_missing_body_names_the_field(conn):  # PF-02
    raw = '{"event_id": "evt_002", "ticket": {"subject": "Sync issue"}}'
    status, body = send(conn, raw)
    assert status == 422
    assert body["error_code"] == "MISSING_FIELD"
    assert body["missing_field"] == "ticket.body"
    assert rows(conn) == 0


def test_invalid_enum_value_is_422_invalid_field(conn):
    payload = json.loads(json.dumps(VALID))
    payload["ticket"]["customer_tier"] = "platinum"
    status, body = send(conn, payload)
    assert (status, body["error_code"]) == (422, "INVALID_FIELD")
    assert body["field"] == "ticket.customer_tier"


def test_json_that_is_not_an_object_is_422(conn):
    status, body = send(conn, "[]")
    assert (status, body["error_code"]) == (422, "INVALID_FIELD")


def test_duplicate_event_is_acknowledged_but_not_stored_twice(conn):  # PF-04
    first = send(conn, VALID)
    second = send(conn, VALID)
    assert first[0] == 201
    assert (second[0], second[1]["error_code"]) == (200, "DUPLICATE_EVENT")
    assert second[1]["ticket_id"] == first[1]["ticket_id"]
    assert rows(conn) == 1
