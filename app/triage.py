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
from app.draft import DECLINE_TEXT, write_draft
from app.handoff import build_case_file
from app.model_stage import (MODE_ANSWER, MODE_INFO, RESCUE_INSTRUCTIONS, agent_note_rule, build_context_pack,
                             run_model_stage)
from app.retrieval import default_index
from app.rules import REPEAT_THRESHOLD_PRIOR, Route, decide
from app.semantic import default_semantic
from app.validator import Validation, validate_decline, validate_draft



def _step(step_id: str, name: str, status: str, summary: str, details: Optional[Dict[str, Any]] = None,
          links: Optional[List[Dict[str, Any]]] = None):
    step = {"id": step_id, "name": name, "status": status, "summary": summary, "details": details or {}}
    if links:
        step["links"] = links  # manual sections the page shows as clickable chips
    return step


def triage_ticket(conn: sqlite3.Connection, ticket_id: str, now: Optional[datetime] = None,
                  model: Any = None, note: Optional[str] = None) -> Dict[str, Any]:
    """Run the pipeline. `model` is optional: with None (the default) nothing changes. With a model
    (see app/model_stage.py) an "answer" route gets a model-written reply, checked for grounding.
    `note` is an optional wording request from the agent for a re-draft; it only reaches the model."""
    row = conn.execute(
        "SELECT ticket_id, event_id, subject, body, customer_id, customer_tier FROM tickets WHERE ticket_id = ?",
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
    diag = run_diagnostics(conn, row["customer_id"], cls.category, current_ticket_id=ticket_id, now=now,
                           event_id=row["event_id"])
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

    # Stage: meaning check (optional, app/semantic.py). Same hold-back as the model rescue below, but with a small
    # embedding model that only compares and writes nothing. If it releases the ticket, the normal extractive draft
    # and its citation check run unchanged. Without the model files this stage does not exist.
    if (route.action == "escalate" and route.reason == "LOW_CONFIDENCE" and not route.hits
            and not coverage.covered and coverage.reason == "unknown_terms" and hits):
        semantic, verdict = default_semantic(), None
        if semantic is not None:
            try:
                verdict = semantic.judge(question, coverage.unknown, hits[0].id)
            except Exception:          # the embedding service stopped answering: carry on without the meaning check
                verdict = None
        if semantic is not None and verdict is not None:
            details = {"closest section by meaning": verdict.section,
                       "similarity": round(verdict.section_cosine, 3),
                       "margin over the next section": round(verdict.margin, 3),
                       "same section as the word search": "yes" if verdict.agrees else "no",
                       "closest manual word, per unfamiliar word": {w: round(c, 3) for w, c in verdict.words.items()}}
            if verdict.release:
                route = Route("answer", None, [], "in scope",
                              "The word check held this ticket back (" + coverage.summary + ") but the meaning check "
                              "found that " + hits[0].id + " answers it.")
                steps.append(_step("meaning", "Meaning check", "done", verdict.detail, details))
            else:
                steps.append(_step("meaning", "Meaning check", "skipped", verdict.detail, details))

    # Closest sections for a person to read. When the manual does not cover a ticket, the case file lists the
    # closest sections as "not a confirmed answer". With a meaning model they are ranked by words AND meaning.
    case_hits = hits
    if not coverage.covered and hits and route.action == "escalate":
        semantic = default_semantic()
        if semantic is not None:
            try:
                everyone = index.search(question, k=index.n)
                order = semantic.fused_ranking(question, [h.id for h in everyone])[:len(hits)]
                by_id = {h.id: h for h in everyone}
                case_hits = [by_id[i] for i in order]
            except Exception:
                case_hits = hits

    # Stage: draft. Only an "answer" gets a reply. The citation check can still turn it into an escalation.
    draft = validation = None
    downgrade_note = None
    model_info = None
    model_flagged = False
    copy_override = None
    info_request = None
    # Stage: model rescue. The word-matching check (every topic word must be known to the manual) holds back tickets
    # that use ordinary words the manual does not happen to contain. With a model, the model may decide that the
    # sections DO answer the ticket. Only a hold-back from that check can be rescued, never a rule (outage, billing,
    # repeat contact...) and never a refusal, and the reply must pass the grounding check like any model reply.
    rescued = None
    if (model is not None and route.action == "escalate" and route.reason == "LOW_CONFIDENCE"
            and not route.hits and not coverage.covered and coverage.reason == "unknown_terms" and hits):
        pack = build_context_pack(subject=row["subject"], body=row["body"], plan=diag.plan, action="escalate",
                                  reason="LOW_CONFIDENCE", open_incidents=diag.open_incidents, first_draft=None,
                                  mode=MODE_ANSWER, agent_note=note)
        pack["instructions"] = RESCUE_INSTRUCTIONS + agent_note_rule(note)
        outcome = run_model_stage(model, pack)
        model_info = {"status": outcome.status, "detail": outcome.detail, "problems": outcome.problems,
                      "role": "rescue",
                      "check": "grounding (app/model_stage.py), weaker than the verbatim citation check"}
        if outcome.status == "accepted":
            rescued = outcome
            route = Route("answer", None, [], "in scope",
                          "The word-matching check held this ticket back (" + coverage.summary + ") but the model found "
                          "that the manual answers it, and its reply passed the grounding check.")
            steps.append(_step("model", "Model: rescue a held-back ticket", "done",
                               "The model decided the manual answers this ticket and wrote a reply that passed the grounding check.",
                               {"sections cited": outcome.citations}))
        else:
            steps.append(_step("model", "Model: rescue a held-back ticket", "skipped",
                               outcome.detail + " The ticket stays held back for a person."))

    if rescued is not None:
        draft, validation, copy_override = rescued.reply, Validation(True, [], rescued.citations), rescued.customer_copy
    elif route.action == "answer":
        draft = write_draft(question, best.id)
        steps.append(_step("draft", "Draft the answer", "done",
                           f"Wrote a draft from {best.id}, copying sentences from the manual and citing each one.",
                           {"section used": f"{best.id} {best.title}", "sentences copied": draft.count("[" + best.id + "]")}))
        validation = validate_draft(draft)
        if validation.ok:
            steps.append(_step("validate", "Verify the citations", "done",
                               "Passed: every sentence is cited, and each cited section really contains it.",
                               {"sections cited": validation.citations}))
        else:
            steps.append(_step("validate", "Verify the citations", "failed",
                               "Failed: " + validation.problems[0],
                               {"problems": validation.problems}))
            downgrade_note = "The draft failed the citation check, so no draft is offered. " + " ".join(validation.problems)
            route = Route("escalate", "LOW_CONFIDENCE", route.hits, route.scope, downgrade_note)
            draft = None
        if model is not None and draft is not None:
            pack = build_context_pack(subject=row["subject"], body=row["body"], plan=diag.plan, action=route.action,
                                      reason=route.reason, open_incidents=diag.open_incidents, first_draft=draft,
                                      agent_note=note)
            outcome = run_model_stage(model, pack)
            model_info = {"status": outcome.status, "detail": outcome.detail, "problems": outcome.problems,
                          "check": "grounding (app/model_stage.py), weaker than the verbatim citation check"}
            if outcome.status == "accepted":
                steps.append(_step("model", "Model: write the final reply", "done",
                                   "The model wrote the reply and it passed the grounding check.",
                                   {"sections cited": outcome.citations}))
                draft, validation = outcome.reply, Validation(True, [], outcome.citations)
                copy_override = outcome.customer_copy
            elif outcome.status == "flagged":
                steps.append(_step("model", "Model: write the final reply", "failed", outcome.detail))
                model_flagged = True
                downgrade_note = outcome.detail + " No draft is offered; a person decides."
                route = Route("escalate", "LOW_CONFIDENCE", route.hits, route.scope, downgrade_note)
                draft = validation = None
            else:
                steps.append(_step("model", "Model: write the final reply", "failed",
                                   outcome.detail, {"problems": outcome.problems}))
    elif route.action == "escalate":
        steps.append(_step("draft", "Draft the answer", "skipped",
                           "No draft: a person has to decide or act, or the manual does not cover this."))
        steps.append(_step("validate", "Verify the citations", "skipped", "Nothing to verify: there is no draft."))
    else:
        decline = validate_decline(DECLINE_TEXT)
        steps.append(_step("draft", "Draft the answer", "skipped",
                           "No answer draft. A polite decline is suggested instead."))
        steps.append(_step("validate", "Verify the citations", "done" if decline.ok else "failed",
                           "The suggested decline cites no section, as it should." if decline.ok
                           else decline.problems[0]))

    # Stage: model information request. Only for a ticket the manual does not cover (LOW_CONFIDENCE), and
    # never for one the model itself flagged. The model may only ask; it cannot answer.
    if (model is not None and route.action == "escalate" and route.reason == "LOW_CONFIDENCE"
            and not model_flagged):
        pack = build_context_pack(subject=row["subject"], body=row["body"], plan=diag.plan, action=route.action,
                                  reason=route.reason, open_incidents=diag.open_incidents, first_draft=None,
                                  mode=MODE_INFO, agent_note=note)
        outcome = run_model_stage(model, pack)
        model_info = {"status": outcome.status, "detail": outcome.detail, "problems": outcome.problems,
                      "check": "information-request check (app/model_stage.py): asks only, states no cause or rule"}
        if outcome.status == "accepted":
            info_request = {"draft": outcome.reply, "customer_copy": outcome.customer_copy,
                            "sections cited": outcome.citations}
            steps.append(_step("model", "Model: write the information request", "done",
                               "The model wrote a tailored request for information and it passed the check.",
                               {"sections cited": outcome.citations}))
        else:
            steps.append(_step("model", "Model: write the information request", "failed", outcome.detail,
                               {"problems": outcome.problems}))

    # Stage: hand-off. Always last, always built: it packs what the agent will read.
    case_file = build_case_file(
        subject=row["subject"], body=row["body"], customer_id=row["customer_id"], tier=row["customer_tier"],
        route=route, diagnostics=diag, hits=case_hits, draft=draft, validation=validation,
        downgrade_note=downgrade_note, coverage=coverage, copy_override=copy_override,
    )
    if model_info is not None:
        case_file["model_stage"] = model_info
    if info_request is not None:
        case_file["information_request"] = info_request
    steps.append(_step("handoff", "Hand to the agent", "done",
                       {"answer": "Case file ready: draft reply with citations.",
                        "escalate": "Case file ready: brief with the reason and the closest sections.",
                        "refuse": "Case file ready: suggested polite decline."}[route.action],
                       {"action": route.action, "reason": route.reason, "next step": case_file["next_step"]}))

    if route.action == "answer":
        headline = (f"Decision: ANSWER. A draft reply citing {best.id} is ready. "
                    "A person reviews it and sends it.")
    elif route.action == "escalate":
        headline = f"Decision: ESCALATE to a person. Reason: {route.reason}. {route.explanation}"
    else:
        headline = f"Decision: REFUSE (suggest a polite decline). {route.explanation}"
    return {
        "ticket_id": ticket_id,
        "steps": steps,
        "decision": {"action": route.action, "reason": route.reason, "headline": headline},
        "case_file": case_file,
    }
