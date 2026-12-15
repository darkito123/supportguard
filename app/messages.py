"""Messages SupportGuard prepares for the agent to review. They are templates, not model output.

Three kinds, one for each thing a human agent does after reading a case:

  - ``info_request``: a polite message that asks the customer for the least that the next step needs.
  - ``escalation``:   a note for the next level of support, plus a suggested ticket to open.
  - the decline text lives in ``app/draft.py`` (``DECLINE_TEXT``).

Nothing here is sent. The agent reads, edits and sends. Nothing here states a fact about Orbitly
either: a template can only ask, hand over, or point to the status page, so it cannot invent an answer.
The wording follows docs/style_guide.md.
"""
from typing import Any, Dict, List, Optional

from app.profile import ASK_OVERRIDES, BRAND

GREETING = "Hello,"
CLOSING = f"{BRAND} Support"

# What to ask the customer, per reason, written for the customer. The agent-side list in
# app/handoff.py (ASK_FOR) has the same keys and the same number of items, in the same order.
CUSTOMER_ASK: Dict[str, List[str]] = {
    "LOW_CONFIDENCE": [
        "A short description of what you are trying to do, and what you expected to happen",
        "One screenshot that shows what you see, and when it happened (date, time and time zone)",
    ],
    "REPEAT_CONTACT": [
        "What happened since our last reply, with the date and time of your latest attempt",
    ],
    "DATA_LOSS": [
        "What disappeared (its name, and where you saw it), and when you last saw it",
    ],
    "BILLING_DISPUTE": [
        "The invoice number, or the date and amount of the charge",
    ],
    "ENTERPRISE_PRIORITY": [
        "Who on your team is affected, and by when you need it working",
    ],
}
CUSTOMER_ASK.update({code: items for code, items in ASK_OVERRIDES.items() if code in CUSTOMER_ASK})

# A suggested priority for the ticket at the next level. It is a suggestion; the agent decides.
SUGGESTED_PRIORITY = {
    "SECURITY": "High",
    "OUTAGE": "High",
    "DATA_LOSS": "High",
    "ENTERPRISE_PRIORITY": "High",
    "LEGAL_PRIVACY": "Normal",
    "BILLING_DISPUTE": "Normal",
    "REPEAT_CONTACT": "Normal",
    "LOW_CONFIDENCE": "Normal",
}

# For the note to another person, the company file's wording for this reason is a rule explanation
# for the demo page, so the note gets a plainer sentence.
NOTE_WHY = {
    "LOW_CONFIDENCE": "The manual does not clearly cover this ticket, so no answer was drafted.",
}

OUTAGE_NOTE = (
    f"This looks like a known issue. Updates are published on the {BRAND} status page, "
    "so that is the best place to follow progress."
)


def info_request(reason_code: Optional[str]) -> Optional[str]:
    """A customer message asking for information, or None when asking would not help.

    OUTAGE gets a short pointer to the status page instead of questions. Reasons where a person
    must act before anything else (SECURITY, LEGAL_PRIVACY) get no message: an agent decides first.
    """
    if reason_code == "OUTAGE":
        return "\n\n".join([GREETING, "Thanks for letting us know.", OUTAGE_NOTE, CLOSING])
    items = CUSTOMER_ASK.get(reason_code or "")
    if not items:
        return None
    lines = [GREETING, "Thanks for getting in touch. To look into this properly, we need a little more detail:"]
    lines.append("\n".join(f"- {item}" for item in items))
    lines.append("Once we have it, a person on the support team will pick it up.")
    lines.append(CLOSING)
    return "\n\n".join(lines)


def _clip(text: str, limit: int = 600) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def escalation(*, subject: str, body: str, customer_id: Optional[str], tier: str,
               reason: Dict[str, str], evidence: List[Dict[str, Any]], history: Dict[str, Any],
               sections: List[Dict[str, Any]], ask_for: List[str], note: Optional[str] = None) -> Dict[str, Any]:
    """The note for the next level of support and the ticket to open for it.

    The note says what the customer wrote, why a person must act, what the history shows, what the
    program found, and what it did NOT do. Every line is either the customer's own words or copied from
    a field of the case file, so the note cannot contain an invented fact.
    """
    code = reason["code"]
    words = sorted({w for e in evidence for w in e.get("words", [])})
    lines = [
        f"Escalation: {reason['label']} ({code})",
        f"Customer: {customer_id or 'unknown'}, plan {tier}",
        f"Subject: {subject}",
        "",
        "What the customer wrote:",
        _clip(body),
        "",
        f"Why this needs a person: {NOTE_WHY.get(code, reason['why'])}",
    ]
    if note:
        lines.append(note)
    n = history.get("earlier contacts, same topic, 7 days", 0)
    incidents = history.get("open incidents") or []
    lines += [
        "",
        "History:",
        f"- earlier contacts on this topic in the last 7 days: {n}",
        f"- open incidents: {', '.join(incidents) if incidents else 'none'}",
    ]
    if words:
        lines.append(f"- words that triggered the flag: {', '.join(words)}")
    if sections:
        lines += ["", "Closest manual sections (not a confirmed answer):"]
        lines += [f"- {s['id']} {s['title']}" for s in sections]
    if ask_for:
        lines += ["", "Still needed from the customer:"] + [f"- {a}" for a in ask_for]
    lines += ["", "Not done: no reply was sent to the customer, and nothing was checked in their account."]
    message = "\n".join(lines)

    ticket = {
        "title": f"[{code}] {subject}",
        "priority": SUGGESTED_PRIORITY.get(code, "Normal"),
        "customer": customer_id or "unknown",
        "plan": tier,
        "category": reason["label"],
        "summary": _clip(body, 300),
        "needed": list(ask_for),
        "note": "Priority and category are suggestions. The agent decides.",
    }
    return {"message": message, "suggested_ticket": ticket}
