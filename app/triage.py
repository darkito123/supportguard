"""The triage pipeline, as a trace.

`triage_ticket` runs the stages that exist and returns a list of steps, one per stage, each
saying what it found. Stages that are not built yet are listed too, marked "not_built", so
you can see the whole pipeline and watch it fill up as modules are added.

Stage order (the plan):
  receive -> classify -> history -> rules -> retrieve -> draft -> validate -> hand-off
"""
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.classifier import classify
from app.diagnostics import run_diagnostics
from app.retrieval import default_index
from app.rules import REPEAT_THRESHOLD_PRIOR, decide

NOT_BUILT_STAGES = [
    ("draft", "Draft the answer", "Write a reply that cites the manual."),
    ("validate", "Verify the citations", "Check that every citation is real and fits the sentence."),
    ("handoff", "Hand to the agent",
     "Bundle draft or brief, citations, reason and history into one case file. The agent reviews and sends."),
]


def _step(step_id: str, name: str, status: str, summary: str, details: Optional[Dict[str, Any]] = None,
          links: Optional[List[Dict[str, Any]]] = None):
    step = {"id": step_id, "name": name, "status": status, "summary": summary, "details": details or {}}
    if links:
        step["links"] = links  # manual sections the page shows as clickable chips
    return step


def triage_ticket(conn: sqlite3.Connection, ticket_id: str, now: Optional[datetime] = None) -> Dict[str, Any]:
    row = conn.execute(
        "SELECT ticket_id, subject, body, customer_id, customer_tier FROM tickets WHERE ticket_id = ?",
        (ticket_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"unknown ticket {ticket_id}")

    steps: List[Dict[str, Any]] = []

    # Stage: classify the topic, and remember it on the stored ticket
    cls = classify(row["subject"], row["body"])
    conn.execute("UPDATE tickets SET category = ? WHERE ticket_id = ?", (cls.category, ticket_id))
    conn.commit()
    if cls.category:
        summary = f"Topic: {cls.category}"
    else:
        summary = "No topic recognised"
    steps.append(_step("classify", "Classify the topic", "done", summary, {
        "category": cls.category,
        "component": cls.component,
        "score": cls.score,
        "matched keywords": cls.matched,
    }))

    # Stage: history lookups
    diag = run_diagnostics(conn, row["customer_id"], cls.category, current_ticket_id=ticket_id, now=now)
    parts = [f"{diag.prior_contacts_7d} earlier contact(s) on this topic in 7 days"]
    parts.append("open incidents: " + (", ".join(diag.open_incidents) if diag.open_incidents else "none"))
    steps.append(_step("history", "Look up history", "done", "; ".join(parts), {
        "customer": row["customer_id"],
        "earlier contacts, same topic, 7 days": diag.prior_contacts_7d,
        "open incidents": diag.open_incidents,
        "plan on account": diag.plan,
        "account state": diag.account_state,
    }))

    # The search and the rules are computed together: the route needs both.
    index = default_index()
    question = f"{row['subject']} {row['body']}"
    hits = index.search(question)
    coverage = index.check_coverage(question, hits)
    route = decide(row["subject"], row["body"], row["customer_tier"], cls, diag, coverage)

    # Stage: escalation rules (reason codes), then the scope check
    fired = [h.reason for h in route.hits]
    if fired:
        rules_summary = "Rule fired: " + ", ".join(fired)
    else:
        rules_summary = "No escalation rule fired"
    rules_summary += "; scope: " + route.scope
    steps.append(_step("rules", "Escalation rules", "done", rules_summary, {
        "reason codes that fired": fired,
        "evidence": "; ".join(f"{h.reason}: {', '.join(h.evidence)}" for h in route.hits),
        "scope check": route.scope,
        "repeat-contact limit": f"{REPEAT_THRESHOLD_PRIOR} earlier contacts, so the 3rd contact or later",
    }))

    # Stage: search the manual, then check the best section really covers the question
    best = hits[0] if hits else None
    if coverage.covered:
        summary = f"Covered: {best.id} {best.title}"
    else:
        summary = "Not covered by the manual. " + coverage.summary
    steps.append(_step("retrieve", "Search the manual", "done", summary, {
        "covered by the manual": "yes" if coverage.covered else "no (" + coverage.reason + ")",
        "best score": coverage.best_score,
        "words matched in best section": coverage.matched,
        "words the manual never mentions": coverage.unknown,
    }, links=[{"id": h.id, "title": h.title, "score": h.score} for h in hits]))

    # Stages not built yet
    for step_id, name, what in NOT_BUILT_STAGES:
        steps.append(_step(step_id, name, "not_built", "Not built yet. " + what))

    if route.action == "answer":
        headline = (f"Decision: ANSWER. A draft reply will be prepared from {best.id}. "
                    "(The draft itself is not built yet.)")
    elif route.action == "escalate":
        headline = f"Decision: ESCALATE to a person. Reason: {route.reason}. {route.explanation}"
    else:
        headline = f"Decision: REFUSE (suggest a polite decline). {route.explanation}"
    return {
        "ticket_id": ticket_id,
        "steps": steps,
        "decision": {"action": route.action, "reason": route.reason, "headline": headline},
    }
