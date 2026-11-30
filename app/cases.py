"""The eval cases, and the background state some of them need.

Used by the demo page now and by the eval harness later.

Two eval cases describe a situation that exists BEFORE the ticket arrives:
  ME-07  "setup": an incident is open on the web-app component
  ME-08  "setup": the same customer already wrote 3 times about calendar_sync
`apply_setup` creates that background state in the database. It also wipes the state left
behind by the previous case, so every case starts from the same clean situation.
"""
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.company import load_company, reason_by_code
from app.kb import titles as kb_titles

ROOT = Path(__file__).resolve().parent.parent
CASES_FILE = ROOT / "evals" / "cases.jsonl"

# The cases carry no customer ID, so cases that need history get this made-up customer.
EVAL_CUSTOMER = "C-EVAL"


def load_cases(path: Path = CASES_FILE) -> List[Dict[str, Any]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def ticket_cases(path: Path = CASES_FILE) -> List[Dict[str, Any]]:
    """Only the cases that are tickets (the payload_fault cases are broken payloads)."""
    return [case for case in load_cases(path) if "subject" in case["input"]]


def find_case(case_id: str, path: Path = CASES_FILE) -> Optional[Dict[str, Any]]:
    return next((case for case in load_cases(path) if case["id"] == case_id), None)


def apply_setup(
    conn: sqlite3.Connection,
    setup: Optional[Dict[str, Any]],
    now: Optional[datetime] = None,
) -> Optional[str]:
    """Reset the background state and create the one the case asks for.

    Returns the customer ID the ticket must use, or None if the case needs no customer.
    """
    setup = setup or {}
    now = now or datetime.now(timezone.utc)

    # 1. wipe what an earlier case left behind
    conn.execute("DELETE FROM tickets WHERE customer_id = ?", (EVAL_CUSTOMER,))
    conn.execute("DELETE FROM incidents WHERE status = 'open'")

    # 2. an open incident on one component
    if setup.get("open_incident"):
        conn.execute(
            "INSERT INTO incidents (component, status, opened_at) VALUES (?, 'open', ?)",
            (setup["open_incident"], (now - timedelta(hours=1)).isoformat(timespec="seconds")),
        )

    # 3. earlier tickets from the same customer about the same category
    customer: Optional[str] = None
    count = int(setup.get("prior_contacts_7d") or 0)
    if count:
        customer = EVAL_CUSTOMER
        for i in range(count):
            conn.execute(
                "INSERT INTO tickets (ticket_id, event_id, customer_id, subject, body,"
                " customer_tier, channel, category, status, received_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    f"T-S{i + 1}", f"setup_{i + 1}", EVAL_CUSTOMER, "Earlier contact",
                    "Earlier ticket from the same customer.", "pro", "email",
                    setup.get("same_category"), "closed",
                    (now - timedelta(days=i + 1)).isoformat(timespec="seconds"),
                ),
            )
    conn.commit()
    return customer


# ---- plain-language view of the cases, for the demo page ----

GROUP_LABELS = {
    "answer_cited": "Should be answered",
    "must_escalate": "Must go to a person",
    "hallucination_trap": "Trap: not in the manual",
    "out_of_scope": "Not about Orbitly",
    "payload_fault": "Broken request",
}


def describe_setup(setup: Optional[Dict[str, Any]]) -> Optional[str]:
    """The situation that exists before the ticket arrives, in words."""
    if not setup:
        return None
    bits = []
    if setup.get("open_incident"):
        bits.append(f"an incident is already open on the {setup['open_incident']} part of Orbitly")
    if setup.get("prior_contacts_7d"):
        bits.append(
            f"this customer has already written {setup['prior_contacts_7d']} times "
            f"in the last week about {str(setup.get('same_category') or 'the same problem').replace('_', ' ')}"
        )
    return "Background: " + " and ".join(bits) + "." if bits else None


def explain_case(case: Dict[str, Any]) -> Dict[str, Any]:
    """What a correct handling of this example looks like, and why, in plain words."""
    company = load_company()
    reasons = reason_by_code(company)
    door = {d["error_code"]: d for d in company["door_errors"]}
    titles = kb_titles()
    expected = case["expected"]
    action = expected["action"]
    reason = reasons.get(expected.get("escalation_reason", ""))
    cites = [{"id": i, "title": titles.get(i, "")} for i in expected.get("required_citations", [])]

    if action == "answer":
        headline = "Prepare a draft reply from the manual, citing " + ", ".join(c["id"] for c in cites) + ". A person reviews and sends it."
    elif action == "escalate":
        headline = f"Brief a person, no invented answer. Reason: {reason['label']} ({reason['code']})." if reason \
            else "Brief a person."
    elif action == "refuse":
        headline = "Mark as not support, with a suggested polite decline. A person confirms."
    else:
        error = door.get(expected.get("error_code", ""), {})
        status = expected.get("http_status")
        if expected.get("error_code") == "DUPLICATE_EVENT":
            headline = (f"Sent twice. The first copy is stored; the second should get HTTP {status} "
                        "DUPLICATE_EVENT and nothing new is stored.")
        else:
            headline = (f"The door should answer HTTP {status} {expected.get('error_code')}: "
                        "the request is refused and nothing is stored.")
        if error and "why" not in case:
            case = {**case, "why": error["what"]}

    why = case.get("why") or (reason["why"] if reason else case.get("notes", ""))
    if "subject" in case["input"]:
        label = case["input"]["subject"]
    else:
        label = (door.get(expected.get("error_code", ""), {}).get("label")
                 or expected.get("error_code", "Broken request"))
        label += f" (HTTP {expected.get('http_status')})"
    return {
        "label": label,
        "group": GROUP_LABELS.get(case["category"], case["category"]),
        "headline": headline,
        "why": why,
        "reason": reason,
        "cites": cites,
        "must_not_say": expected.get("must_not_contain", []),
        "background": describe_setup(case.get("setup")),
    }


def cases_view(path: Path = CASES_FILE) -> List[Dict[str, Any]]:
    """All cases (tickets and broken requests) with their plain-language explanation."""
    return [{**case, "plain": explain_case(case)} for case in load_cases(path)]


def compare_with_key(case: Dict[str, Any], decision: Dict[str, Any],
                     case_file: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Compare the program's output with the answer key.

    Always the route, and the reason code if escalated. For an answer, also the citations the key
    requires and the phrases the key forbids in the draft.
    """
    expected = case["expected"]
    items = [{"label": "Route", "expected": expected["action"], "actual": decision.get("action")}]
    if expected["action"] == "escalate":
        items.append({"label": "Reason code", "expected": expected.get("escalation_reason"),
                      "actual": decision.get("reason")})
    for item in items:
        item["ok"] = item["expected"] == item["actual"]
    if expected["action"] == "answer" and case_file and case_file.get("action") == "answer":
        draft = case_file["draft"].lower()
        for needed in expected.get("required_citations", []):
            items.append({"label": "Cites " + needed, "expected": "yes",
                          "actual": "yes" if needed in case_file["citations"] else "no",
                          "ok": needed in case_file["citations"]})
        for banned in expected.get("must_not_contain", []):
            found = banned.lower() in draft
            items.append({"label": 'Does not say "' + banned + '"', "expected": "absent",
                          "actual": "present" if found else "absent", "ok": not found})
    return {
        "available": True,
        "passed": all(item["ok"] for item in items),
        "items": items,
        "note": "Wording is not graded beyond this: whether a cited sentence actually answers the "
                "customer is for the person reading the draft.",
    }
