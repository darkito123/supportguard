"""The case file: everything the support agent gets for one ticket.

A person reads every ticket. This module bundles what SupportGuard found so the person can
decide in a minute instead of starting from scratch:

  - what the customer wrote, their plan, and the decision with its reason;
  - the evidence behind the decision (which rule fired and on which words);
  - the history (earlier contacts, open incidents);
  - for "answer": the draft reply and the result of the citation check;
  - for "escalate": a brief, with no invented answer, plus the manual sections that came closest;
  - for "refuse": a suggested polite decline.

It only collects and arranges. It decides nothing.
"""
from typing import Any, Dict, List, Optional

from app.company import load_company, reason_by_code
from app.draft import DECLINE_TEXT, section_texts
from app.validator import Validation


def _sections(hits, only_first: bool) -> List[Dict[str, Any]]:
    texts = section_texts()
    chosen = hits[:1] if only_first else hits
    return [{"id": h.id, "title": h.title, "score": h.score, "text": texts.get(h.id, "")} for h in chosen]


def build_case_file(
    *,
    subject: str,
    body: str,
    customer_id: Optional[str],
    tier: str,
    route,
    diagnostics,
    hits,
    draft: Optional[str],
    validation: Optional[Validation],
    downgrade_note: Optional[str] = None,
) -> Dict[str, Any]:
    reason = None
    if route.reason:
        info = reason_by_code(load_company())[route.reason]
        reason = {"code": route.reason, "label": info["label"], "why": info["why"]}

    case: Dict[str, Any] = {
        "action": route.action,
        "ticket": {"subject": subject, "body": body, "customer": customer_id, "tier": tier},
        "reason": reason,
        "evidence": [{"reason": h.reason, "words": list(h.evidence)} for h in route.hits],
        "scope": route.scope,
        "history": {
            "earlier contacts, same topic, 7 days": diagnostics.prior_contacts_7d,
            "open incidents": list(diagnostics.open_incidents),
            "plan on account": diagnostics.plan,
        },
    }
    if route.action == "answer":
        case["sections"] = _sections(hits, only_first=True)
        case["draft"] = draft
        case["citations"] = validation.citations if validation else []
        case["check"] = {"ok": bool(validation and validation.ok), "problems": list(validation.problems) if validation else []}
        case["next_step"] = "Read the draft, open the cited section, and send it if it answers the question."
    elif route.action == "escalate":
        case["sections"] = _sections(hits, only_first=False)
        why = reason["why"] if reason else ""
        lines = [f"Reason: {reason['label']} ({reason['code']}). {why}" if reason else "Reason: unknown."]
        if downgrade_note:
            lines.append(downgrade_note)
        if route.reason == "LOW_CONFIDENCE":
            lines.append("The sections below are the closest matches. They are not a confirmed answer.")
        case["brief"] = lines
        case["next_step"] = "Decide or act yourself. No reply was drafted."
    else:
        case["sections"] = []
        case["decline"] = DECLINE_TEXT
        case["next_step"] = "Confirm that this is not a support request, then send or edit the decline."
    return case
