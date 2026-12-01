"""Read held-out tickets from a plain text file.

The file is written by a person, one block per ticket:

    --- TICKET 1 ---
    Plan: Starter
    Subject: Optional. If missing, the first words of the wording are used.
    Setup: No open incidents; normal account state.
    Wording:
    "The customer's message, in quotes, on one or more lines."
    Expected outcome: ESCALATE            (ANSWER, ESCALATE or REFUSE)
    Reason code: BILLING_DISPUTE          (only for ESCALATE; "None" otherwise)
    Cited section: KB-302                 (only for ANSWER; "KB-204, KB-205" for several)
    Notes: anything, ignored by the program

Setup lines understood (anything else stops the run with a clear message, so a typo cannot
silently turn into "no setup"):
    "No open incidents ..."                       -> nothing special
    "Open incident on <component>"                -> an open incident on web-app, api, calendar-sync or webhooks
    "N prior tickets ... about <topic words>"     -> N earlier tickets from the same customer on that topic
These are the same two kinds of background state the 34 example cases use.

The file is read, never changed. Expected outcomes are the author's, written before the run.
"""
import re
from pathlib import Path
from typing import Any, Dict, List

from app.classifier import CATEGORY_ORDER
from app.company import load_company

ACTIONS = {"ANSWER": "answer", "ESCALATE": "escalate", "REFUSE": "refuse"}
SUBJECT_WORDS = 8
FIELD_NAMES = "Plan|Subject|Setup|Wording|Expected outcome|Reason code|Cited section|Notes"


class HoldoutError(ValueError):
    pass


def _field(block: str, name: str) -> str:
    m = re.search(rf"^{name}:[ \t]*(.*?)(?=^(?:{FIELD_NAMES}):|\Z)", block, re.M | re.S)
    return m.group(1).strip() if m else ""


def parse_setup(text: str, where: str) -> Dict[str, Any]:
    low = text.lower()
    if not low:
        raise HoldoutError(f"{where}: the Setup line is missing")
    if low.startswith("no open incident"):
        return {}
    setup: Dict[str, Any] = {}
    m = re.search(r"open incident on ([a-z\- ]+)", low)
    if m:
        wanted = m.group(1).strip()
        components = {c["id"]: c for c in load_company()["components"]}
        found = [cid for cid, c in components.items() if cid == wanted.replace(" ", "-") or c["name"].lower() == wanted]
        if not found:
            raise HoldoutError(f"{where}: unknown component '{wanted}'. Known: {', '.join(components)}")
        setup["open_incident"] = found[0]
    m = re.search(r"(\d+) prior tickets?.*? about ([a-z ]+)", low)
    if m:
        words = set(m.group(2).split())
        matches = [c for c in CATEGORY_ORDER if set(c.split("_")) <= words]
        if len(matches) != 1:
            raise HoldoutError(f"{where}: cannot tell the topic from '{m.group(2).strip()}'. Topics: {', '.join(CATEGORY_ORDER)}")
        setup["prior_contacts_7d"] = int(m.group(1))
        setup["same_category"] = matches[0]
    if not setup:
        raise HoldoutError(f"{where}: cannot read the Setup line: '{text}'")
    return setup


def parse_holdout(text: str, prefix: str = "H") -> List[Dict[str, Any]]:
    blocks = re.split(r"^--- TICKET (\d+) ---\s*$", text, flags=re.M)
    cases = []
    for number, block in zip(blocks[1::2], blocks[2::2]):
        where = f"ticket {number}"
        plan = _field(block, "Plan").lower()
        if plan not in {"starter", "pro", "business", "enterprise"}:
            raise HoldoutError(f"{where}: unknown plan '{plan}' (use Starter, Pro, Business or Enterprise)")
        wording = _field(block, "Wording").strip().strip('"“”').strip()
        if not wording:
            raise HoldoutError(f"{where}: no wording")
        outcome = _field(block, "Expected outcome").upper()
        if outcome not in ACTIONS:
            raise HoldoutError(f"{where}: expected outcome must be ANSWER, ESCALATE or REFUSE, not '{outcome}'")
        reason = _field(block, "Reason code").split("(")[0].strip().upper()
        reason = None if reason in ("", "NONE") else reason
        if outcome == "ESCALATE" and not reason:
            raise HoldoutError(f"{where}: an ESCALATE needs a reason code")
        if outcome != "ESCALATE" and reason:
            raise HoldoutError(f"{where}: only an ESCALATE has a reason code")
        cited = re.findall(r"KB-\d+", _field(block, "Cited section"))
        if outcome == "ANSWER" and not cited:
            raise HoldoutError(f"{where}: an ANSWER needs a cited section")
        subject = _field(block, "Subject") or " ".join(wording.split()[:SUBJECT_WORDS])
        expected: Dict[str, Any] = {"action": ACTIONS[outcome]}
        if reason:
            expected["escalation_reason"] = reason
        if cited:
            expected["required_citations"] = cited
        cases.append({
            "id": f"{prefix}-{int(number):02d}",
            "category": "held_out",
            "input": {"subject": subject, "body": wording, "customer_tier": plan, "channel": "email"},
            "setup": parse_setup(_field(block, "Setup"), where),
            "expected": expected,
        })
    if not cases:
        raise HoldoutError("no '--- TICKET n ---' blocks found")
    return cases


def load_holdout(path: Path, prefix: str = "H") -> List[Dict[str, Any]]:
    return parse_holdout(Path(path).read_text(encoding="utf-8"), prefix)
