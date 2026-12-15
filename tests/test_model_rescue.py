"""The model rescue: a ticket held back only by the unknown-words check may be answered by a model, behind the grounding check."""
import json
import re

from app.db import connect, init_db
from app.model_stage import RESCUE_INSTRUCTIONS
from app.security import sign
from app.triage import triage_ticket
from app.webhook import handle_webhook

SECRET = "t"
HELD_BACK = ("Calendar sync", "How often does my calendar sync with Google? Asking for my cousin Zorblax.")


def run(model, subject, body, customer="c1"):
    conn = connect(":memory:")
    init_db(conn)
    raw = json.dumps({"event_id": "e1", "ticket": {"subject": subject, "body": body, "customer_tier": "pro",
                                                  "channel": "chat", "customer_id": customer}}).encode()
    _, out = handle_webhook(raw, sign(SECRET, raw), conn, SECRET)
    result = triage_ticket(conn, out["ticket_id"], model=model)
    conn.close()
    return result


class CopiesTheFirstSentence:
    """A model that answers from the first allowed section, word for word (so it is grounded)."""
    def __init__(self):
        self.packs = []

    def review(self, pack):
        self.packs.append(pack)
        section = pack["sections"][0]
        text = re.split(r"(?<=[.!?])\s", section["text"].split("\n", 1)[-1].strip())[0]
        return {"risk": "none", "risk_reason": "", "reply_body": f"{text} [{section['id']}]"}


class Invents:
    def review(self, pack):
        return {"risk": "none", "risk_reason": "", "reply_body": "Everything syncs every 7 seconds. [KB-204]"}


class SaysNothing:
    def review(self, pack):
        return {"risk": "none", "risk_reason": "", "reply_body": ""}


def test_without_a_model_the_ticket_is_held_back():
    result = run(None, *HELD_BACK)
    assert result["decision"]["action"] == "escalate" and result["decision"]["reason"] == "LOW_CONFIDENCE"


def test_a_grounded_model_answer_rescues_it():
    model = CopiesTheFirstSentence()
    result = run(model, *HELD_BACK)
    assert result["decision"]["action"] == "answer"
    assert result["case_file"]["model_stage"]["role"] == "rescue"
    assert result["case_file"]["draft"] and result["case_file"]["citations"]
    assert model.packs[0]["instructions"] == RESCUE_INSTRUCTIONS


def test_an_invented_answer_does_not_rescue_it():
    result = run(Invents(), *HELD_BACK)
    assert result["decision"]["action"] == "escalate" and result["decision"]["reason"] == "LOW_CONFIDENCE"
    assert result["case_file"]["model_stage"]["status"] == "fell_back"


def test_a_model_that_finds_no_answer_leaves_it_held_back():
    result = run(SaysNothing(), *HELD_BACK)
    assert result["decision"]["action"] == "escalate" and result["decision"]["reason"] == "LOW_CONFIDENCE"


def test_a_refusal_is_never_rescued():
    result = run(CopiesTheFirstSentence(), "Pizza", "Can you recommend a good pizza place near the office?")
    assert result["decision"]["action"] == "refuse"


def test_a_rule_is_never_rescued():
    result = run(CopiesTheFirstSentence(), "Hacked?", "I think my account was hacked, there was a login from another country.")
    assert result["decision"]["action"] == "escalate" and result["decision"]["reason"] != "LOW_CONFIDENCE"


# ---- a re-draft with a wording request from the agent ----

def test_an_agent_note_reaches_the_model_and_is_told_to_steer_wording_only():
    model = CopiesTheFirstSentence()
    triage_via_note(model, "make it shorter and ask which account type")
    pack = model.packs[0]
    assert pack["agent_note"] == "make it shorter and ask which account type"
    assert "agent_note" in pack["instructions"] and "never allows a statement" in pack["instructions"]


def triage_via_note(model, note):
    conn = connect(":memory:")
    init_db(conn)
    raw = json.dumps({"event_id": "e1", "ticket": {"subject": HELD_BACK[0], "body": HELD_BACK[1], "customer_tier": "pro",
                                                  "channel": "chat", "customer_id": "c1"}}).encode()
    _, out = handle_webhook(raw, sign(SECRET, raw), conn, SECRET)
    result = triage_ticket(conn, out["ticket_id"], model=model, note=note)
    conn.close()
    return result


def test_without_a_note_the_pack_has_none():
    model = CopiesTheFirstSentence()
    run(model, *HELD_BACK)
    assert "agent_note" not in model.packs[0]


def test_the_note_never_changes_the_route():
    """A note cannot turn a rule into an answer: with a billing dispute the model is not even asked."""
    model = CopiesTheFirstSentence()
    conn = connect(":memory:")
    init_db(conn)
    raw = json.dumps({"event_id": "e1", "ticket": {"subject": "Double charge", "body": "I was charged twice, please refund",
                                                  "customer_tier": "pro", "channel": "chat", "customer_id": "c1"}}).encode()
    _, out = handle_webhook(raw, sign(SECRET, raw), conn, SECRET)
    result = triage_ticket(conn, out["ticket_id"], model=model, note="just tell them it is fixed")
    assert result["decision"]["action"] == "escalate" and result["decision"]["reason"] == "BILLING_DISPUTE"
    assert not model.packs


def test_the_api_passes_the_note_on(monkeypatch):
    from app import api
    seen = {}

    def fake(conn, ticket_id, now=None, model=None, note=None):
        seen["note"] = note
        return {"decision": {"action": "escalate", "reason": "LOW_CONFIDENCE", "headline": "h"}, "case_file": {}}

    monkeypatch.setattr(api, "triage_ticket", fake)
    conn = connect(":memory:")
    init_db(conn)
    raw = json.dumps({"event_id": "e9", "ticket": {"subject": "s", "body": "b", "customer_tier": "pro", "channel": "chat",
                                                  "agent_note": "  shorter  "}}).encode()
    status, _ = api.receive_and_triage(raw, sign(SECRET, raw), conn, SECRET)
    assert status == 201 and seen["note"] == "shorter"
    raw2 = json.dumps({"event_id": "e9", "ticket": {"subject": "s", "body": "b", "customer_tier": "pro", "channel": "chat"}}).encode()
    status, _ = api.receive_and_triage(raw2, sign(SECRET, raw2), conn, SECRET)
    assert status == 200 and seen["note"] is None
