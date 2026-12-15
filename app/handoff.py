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
from app.draft import DECLINE_TEXT, customer_copy, section_texts
from app.governance import load_metadata
from app.messages import escalation, info_request
from app.profile import ASK_OVERRIDES
from app.validator import Validation


# What to ask the customer for, per reason. Only what the next step needs (see docs/style_guide.md).
# No entry: a person decides first, or asking would only slow things down.
ASK_FOR = {
    "LOW_CONFIDENCE": ["A short description of what the customer is trying to do, and what they expected to happen",
                       "One screenshot that shows it, and when it happened (date, time and time zone)"],
    "OUTAGE": ["Nothing: point the customer to the status page"],
    "REPEAT_CONTACT": ["What happened since the last answer, with the date and time of the latest attempt"],
    "DATA_LOSS": ["What disappeared (its name, and where it was seen), and when it was last seen"],
    "BILLING_DISPUTE": ["The invoice number or the date and amount of the charge"],
    "ENTERPRISE_PRIORITY": ["Who is affected, and by when the team needs it working"],
}

ASK_FOR.update({code: items for code, items in ASK_OVERRIDES.items() if code in ASK_FOR})


def _sections(hits, only_first: bool) -> List[Dict[str, Any]]:
    texts = section_texts()
    chosen = hits[:1] if only_first else hits
    return [{"id": h.id, "title": h.title, "score": h.score, "text": texts.get(h.id, "")} for h in chosen]


def knowledge_feedback(coverage, hits) -> Optional[Dict[str, Any]]:
    """A candidate gap in the manual, or None.

    When the closest section shares words with the ticket but the ticket also uses words the manual
    never mentions, the manual MAY be missing something. Only a person can tell (the customer's own
    word may simply be a name, like a city), so this is a prompt to look, never a claim.
    """
    if coverage is None or coverage.covered or coverage.reason != "unknown_terms" or not coverage.unknown or not hits:
        return None
    closest = hits[0].id
    try:
        owner = load_metadata().get(closest, {}).get("owner")
    except (OSError, ValueError, KeyError):
        owner = None
    words = ", ".join(coverage.unknown)
    text = (f"Possible gap: the customer used words the manual never mentions ({words}). "
            f"The closest section is {closest} {hits[0].title}" + (f" (owner: {owner})" if owner else "") + ". "
            "If this question will come again, consider adding or updating a section (docs/contributor_guide.md). "
            "It may also be an ordinary word, such as a city name, and need no change.")
    return {"closest_section": closest, "owner": owner, "words": list(coverage.unknown), "text": text}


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
    coverage=None,
    copy_override: Optional[str] = None,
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
        case["customer_copy"] = copy_override or (customer_copy(draft) if draft else None)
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
        lines.append("What it means: a person has to decide or act; no answer was drafted, because the manual cannot be trusted to give one here.")
        case["brief"] = lines
        case["ask_for"] = ASK_FOR.get(route.reason, [])
        case["customer_message"] = info_request(route.reason)
        case["escalation"] = escalation(
            subject=subject, body=body, customer_id=customer_id, tier=tier, reason=reason,
            evidence=case["evidence"], history=case["history"], sections=case["sections"],
            ask_for=case["ask_for"], note=downgrade_note)
        feedback = knowledge_feedback(coverage, hits) if route.reason == "LOW_CONFIDENCE" else None
        if feedback:
            case["kb_feedback"] = feedback
        case["next_step"] = ("Decide or act yourself. Two optional drafts are ready: a message to ask the customer "
                             "for details, and a note for the next level with a suggested ticket.")
    else:
        case["sections"] = []
        case["decline"] = DECLINE_TEXT
        case["customer_message"] = DECLINE_TEXT
        case["next_step"] = "Confirm that this is not a support request, then send or edit the decline."
    return case
