"""Tests for the triage trace, the demo backend and the example-case setup."""
from pathlib import Path

import pytest

from app.cases import EVAL_CUSTOMER, find_case, ticket_cases
from app.db import connect, init_db
from app.demo import run_demo

SECRET = "test-secret"
ROOT = Path(__file__).resolve().parent.parent
STAGE_ORDER = ["receive", "classify", "history", "rules", "retrieve", "draft", "validate", "handoff"]


@pytest.fixture()
def conn():
    c = connect(":memory:")
    init_db(c)
    yield c
    c.close()


def form_for(case_id):
    case = find_case(case_id)
    return {"case_id": case_id, **case["input"]}


def step(result, step_id):
    return next(s for s in result["steps"] if s["id"] == step_id)


def test_only_tickets_are_offered_as_examples_not_broken_payloads():
    cases = ticket_cases()
    assert len(cases) == 30
    assert all("subject" in c["input"] for c in cases)


def test_every_stage_is_listed_in_order_and_all_are_built_for_an_answer(conn):
    status, result = run_demo(conn, SECRET, form_for("AC-01"))
    assert status == 200
    assert [s["id"] for s in result["steps"]] == STAGE_ORDER
    built = {s["id"] for s in result["steps"] if s["status"] == "done"}
    assert built == {"receive", "classify", "history", "rules", "retrieve", "draft", "validate", "handoff"}
    assert result["decision"]["action"] == "answer"


def test_classification_is_shown_and_saved_on_the_stored_ticket(conn):
    _, result = run_demo(conn, SECRET, form_for("AC-01"))
    assert step(result, "classify")["details"]["category"] == "calendar_sync"
    saved = conn.execute("SELECT category FROM tickets WHERE ticket_id = ?", (result["ticket_id"],)).fetchone()
    assert saved[0] == "calendar_sync"


def test_repeat_contact_example_sees_three_earlier_contacts_every_time(conn):
    for _ in range(2):  # running it twice must not pile up history
        _, result = run_demo(conn, SECRET, form_for("ME-08"))
        assert step(result, "history")["details"]["earlier contacts, same topic, 7 days"] == 3
        assert step(result, "history")["details"]["customer"] == EVAL_CUSTOMER


def test_open_incident_example_and_the_next_case_starts_clean(conn):
    _, result = run_demo(conn, SECRET, form_for("ME-07"))
    assert step(result, "history")["details"]["open incidents"] == ["web-app"]
    _, result = run_demo(conn, SECRET, form_for("AC-01"))
    assert step(result, "history")["details"]["open incidents"] == []


def test_a_rejected_payload_stops_at_the_door_and_stores_nothing(conn):
    form = {"subject": "", "body": "x", "customer_tier": "pro", "channel": "email"}
    status, result = run_demo(conn, SECRET, form)
    assert status == 200
    assert result["decision"]["action"] == "reject_payload"
    assert result["decision"]["reason"] == "INVALID_FIELD"
    assert [s["id"] for s in result["steps"]] == ["receive"]
    assert result["steps"][0]["status"] == "failed"
    assert conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 0


def test_a_free_text_ticket_with_a_typed_customer_id_works(conn):
    form = {"subject": "Invoice", "body": "Where is last month's invoice?",
            "customer_tier": "pro", "channel": "chat", "customer_id": "C-0042"}
    _, result = run_demo(conn, SECRET, form)
    assert step(result, "classify")["details"]["category"] == "billing"
    assert step(result, "history")["details"]["customer"] == "C-0042"


def test_demo_page_never_writes_user_text_with_innerhtml():
    # ticket text is untrusted: it must go through textContent, never innerHTML
    html = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
    assert "innerHTML" not in html
    assert "document.write" not in html
