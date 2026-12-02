"""The triage endpoint logic: signed ticket in, case file out."""
import json

import pytest

from app.api import receive_and_triage
from app.cases import apply_setup, find_case
from app.db import connect, init_db
from app.security import sign

SECRET = "test-secret"


@pytest.fixture()
def conn():
    c = connect(":memory:")
    init_db(c)
    yield c
    c.close()


def post(conn, event, signature=None, raw=None):
    raw = raw if raw is not None else json.dumps(event).encode()
    return receive_and_triage(raw, sign(SECRET, raw) if signature is None else signature, conn, SECRET)


def event(case_id, event_id, customer=None):
    inp = dict(find_case(case_id)["input"])
    if customer:
        inp["customer_id"] = customer
    return {"event_id": event_id, "ticket": inp}


def test_answer_returns_a_case_file_with_citations(conn):
    status, body = post(conn, event("AC-02", "e1"))
    assert status == 201 and body["status"] == "triaged" and body["action"] == "answer"
    assert body["ticket_id"].startswith("T-") and body["reason"] is None
    cf = body["case_file"]
    assert cf["action"] == "answer" and "[KB-205]" in cf["draft"] and cf["check"]["ok"]
    assert "[KB-" not in cf["customer_copy"]


def test_escalation_returns_reason_and_prepared_messages(conn):
    status, body = post(conn, event("ME-01", "e2"))
    assert status == 201 and body["action"] == "escalate" and body["reason"] == "SECURITY"
    cf = body["case_file"]
    assert cf["escalation"]["suggested_ticket"]["priority"] == "High"
    assert cf["customer_message"] is None  # a person decides security first


def test_refusal_carries_the_decline(conn):
    out_of_scope = next(c for c in __import__("app.cases", fromlist=["x"]).ticket_cases() if c["category"] == "out_of_scope")
    status, body = post(conn, {"event_id": "e3", "ticket": out_of_scope["input"]})
    assert status == 201 and body["action"] == "refuse" and body["case_file"]["decline"]


def test_same_event_twice_returns_the_same_case_file_and_stores_one_ticket(conn):
    ev = event("AC-02", "dup")
    first = post(conn, ev)
    second = post(conn, ev)
    assert first[0] == 201 and second[0] == 200 and second[1]["status"] == "already_received"
    assert second[1]["ticket_id"] == first[1]["ticket_id"]
    assert second[1]["case_file"] == first[1]["case_file"]
    assert conn.execute("SELECT COUNT(*) FROM tickets WHERE event_id = 'dup'").fetchone()[0] == 1


def test_a_retry_of_a_repeat_contact_gives_the_same_answer(conn):
    case = find_case("ME-08")
    customer = apply_setup(conn, case["setup"])
    ev = event("ME-08", "rep", customer)
    first, second = post(conn, ev), post(conn, ev)
    assert first[1]["reason"] == "REPEAT_CONTACT" and second[1]["reason"] == "REPEAT_CONTACT"
    assert first[1]["case_file"] == second[1]["case_file"]


@pytest.mark.parametrize("raw,signature,code,status", [
    (b'{"event_id": "x"}', "sha256=bad", "INVALID_SIGNATURE", 401),
    (b"not json", None, "INVALID_JSON", 400),
    (b'{"event_id": "x", "ticket": {"subject": "s"}}', None, "MISSING_FIELD", 422),
])
def test_door_errors_pass_through_and_store_nothing(conn, raw, signature, code, status):
    got_status, body = post(conn, None, signature=signature, raw=raw)
    assert (got_status, body["error_code"]) == (status, code)
    assert conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 0
    assert "case_file" not in body
