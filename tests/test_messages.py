"""The drafted messages: ask for information, note for the next level, suggested ticket."""
import re

from app.draft import DECLINE_TEXT
from app.handoff import ASK_FOR
from app.messages import CUSTOMER_ASK, SUGGESTED_PRIORITY, escalation, info_request
from app.validator import validate_decline

REASON = {"code": "BILLING_DISPUTE", "label": "Billing dispute", "why": "Money is involved, so a person must check."}


def _esc(**kw):
    args = dict(subject="Charged twice", body="I was charged twice this month.", customer_id="C-1", tier="pro",
                reason=REASON, evidence=[{"reason": "BILLING_DISPUTE", "words": ["charged twice"]}],
                history={"earlier contacts, same topic, 7 days": 1, "open incidents": []},
                sections=[{"id": "KB-302", "title": "Seats and plan"}], ask_for=["The invoice number"])
    args.update(kw)
    return escalation(**args)


def test_customer_and_agent_ask_lists_match():
    for code, items in CUSTOMER_ASK.items():
        assert len(items) == len(ASK_FOR[code]), code
    for code, items in ASK_FOR.items():
        if code != "OUTAGE":
            assert code in CUSTOMER_ASK, code


def test_info_request_lists_every_item_and_has_greeting_and_closing():
    text = info_request("LOW_CONFIDENCE")
    assert text.startswith("Hello,") and text.rstrip().endswith("Orbitly Support")
    for item in CUSTOMER_ASK["LOW_CONFIDENCE"]:
        assert item in text
    assert "expected to happen" in text


def test_info_request_has_no_citations_and_no_promises_about_time():
    for code in CUSTOMER_ASK:
        text = info_request(code)
        assert not re.search(r"\[KB-\d+\]", text)
        assert not re.search(r"\b(within|hours?|minutes?|today|tomorrow)\b", text.lower()), code
        assert validate_decline(text).ok


def test_security_and_legal_get_no_customer_message():
    assert info_request("SECURITY") is None
    assert info_request("LEGAL_PRIVACY") is None
    assert info_request(None) is None


def test_outage_points_to_status_page_and_asks_nothing():
    text = info_request("OUTAGE")
    assert "status page" in text and "?" not in text and "- " not in text


def test_escalation_note_contains_what_the_agent_needs():
    out = _esc()
    msg = out["message"]
    for needed in ["Billing dispute (BILLING_DISPUTE)", "C-1", "I was charged twice", "Money is involved",
                   "charged twice", "KB-302 Seats and plan", "The invoice number", "Not done:"]:
        assert needed in msg, needed
    assert "none" in msg  # no open incidents


def test_escalation_lists_open_incidents():
    out = _esc(history={"earlier contacts, same topic, 7 days": 3, "open incidents": ["api"]})
    assert "open incidents: api" in out["message"] and "last 7 days: 3" in out["message"]


def test_long_body_is_clipped():
    out = _esc(body="word " * 400)
    assert len(out["message"]) < 1500 and "…" in out["message"]


def test_suggested_ticket_fields_and_priority():
    t = _esc()["suggested_ticket"]
    assert t["title"] == "[BILLING_DISPUTE] Charged twice"
    assert t["priority"] == SUGGESTED_PRIORITY["BILLING_DISPUTE"] == "Normal"
    assert t["needed"] == ["The invoice number"] and "suggestion" in t["note"]
    sec = dict(REASON, code="SECURITY", label="Security")
    assert _esc(reason=sec)["suggested_ticket"]["priority"] == "High"


def test_every_reason_has_a_priority():
    from app.company import load_company
    for r in load_company()["reasons"]:
        assert r["code"] in SUGGESTED_PRIORITY


def test_no_employer_terms_in_messages():
    import inspect, app.messages as m
    src = inspect.getsource(m).lower()
    for term in ["back desk", "n-level", "tr_00"]:
        assert term not in src


def test_every_example_case_file_has_the_right_messages():
    """Run all example tickets through the real pipeline and check what each case file carries."""
    from app.cases import ticket_cases
    from app.db import connect, init_db
    from app.demo import run_demo
    seen = {"answer": 0, "escalate": 0, "refuse": 0}
    for case in ticket_cases():
        conn = connect(":memory:")
        init_db(conn)
        _, result = run_demo(conn, "s", {"case_id": case["id"], **case["input"]})
        conn.close()
        cf = result["case_file"]
        seen[cf["action"]] += 1
        if cf["action"] == "escalate":
            assert cf["escalation"]["message"].startswith("Escalation: ")
            assert cf["escalation"]["suggested_ticket"]["title"].startswith("[" + cf["reason"]["code"] + "]")
            assert "customer_message" in cf
            if cf["customer_message"]:
                assert "[KB-" not in cf["customer_message"]
        elif cf["action"] == "refuse":
            assert cf["customer_message"] == DECLINE_TEXT
        else:
            assert "escalation" not in cf and "customer_message" not in cf
    assert all(seen.values()), seen


def test_knowledge_feedback_only_for_unknown_words_and_names_the_owner():
    from types import SimpleNamespace as NS
    from app.handoff import knowledge_feedback
    hit = NS(id="KB-206", title="Time zone handling")
    gap = NS(covered=False, reason="unknown_terms", unknown=["lisbon", "remote"])
    fb = knowledge_feedback(gap, [hit])
    assert fb["closest_section"] == "KB-206" and fb["owner"] == "Scheduling" and fb["words"] == ["lisbon", "remote"]
    assert "may also be an ordinary word" in fb["text"] and "lisbon, remote" in fb["text"]
    assert knowledge_feedback(NS(covered=True, reason="ok", unknown=[]), [hit]) is None
    assert knowledge_feedback(NS(covered=False, reason="no_match", unknown=["x"]), [hit]) is None
    assert knowledge_feedback(gap, []) is None
    assert knowledge_feedback(None, [hit]) is None


def test_ac06_page_data_carries_the_feedback():
    from app.cases import find_case
    from app.db import connect, init_db
    from app.demo import run_demo
    case = find_case("AC-06")
    conn = connect(":memory:")
    init_db(conn)
    _, result = run_demo(conn, "s", {"case_id": "AC-06", **case["input"]})
    fb = result["case_file"]["kb_feedback"]
    assert fb["closest_section"] == "KB-206" and "lisbon" in fb["words"]
