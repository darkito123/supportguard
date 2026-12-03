"""Run a file of test tickets through SupportGuard with the active knowledge base and print one line each.

Usage:
  python scripts/try_kb.py examples/n8n_tickets.json            (the knowledge base from SUPPORTGUARD_KB_DIR)
  python scripts/try_kb.py my_tickets.json --full               (also print the draft or the closest sections)

The file is JSON: {"tickets": [{"id", "subject", "body", "plan", "expect"}]} or just the list. `expect`
(answer, escalate or refuse) is optional: it is only compared with what SupportGuard did.
Nothing is stored or sent: every ticket runs in a throw-away in-memory database, without customer history.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import profile  # noqa: E402
from app.mcp_server import triage_ticket  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tickets", type=Path)
    ap.add_argument("--full", action="store_true", help="print the customer copy or the closest sections")
    args = ap.parse_args()
    data = json.loads(args.tickets.read_text(encoding="utf-8"))
    tickets = data["tickets"] if isinstance(data, dict) else data
    kb = str(profile.KB_DIR) if profile.CUSTOM else "built-in Orbitly manual"
    print(f"Knowledge base: {kb}   (brand: {profile.BRAND})\n")
    same = known = 0
    for t in tickets:
        r = triage_ticket(t["subject"], t["body"], t.get("plan", "pro"))
        case = r["case_file"]
        label = r["action"] + (f" {r['reason']}" if r["reason"] else "")
        exp = t.get("expect")
        mark = ""
        if exp:
            known += 1
            ok = exp == r["action"]
            same += ok
            mark = "  ok" if ok else f"  expected {exp}"
        print(f"{t.get('id', '-'):5} {t['subject'][:42]:42} -> {label}{mark}")
        sections = case.get("sections") or []
        if sections:
            top = sections[0]
            print(f"      closest: {top['id']} {top['title'][:60]}")
        if args.full:
            text = case.get("customer_copy") or case.get("customer_message") or "(no customer message: a person handles this one first)"
            print("      " + text.replace("\n", "\n      ") + "\n")
    if known:
        print(f"\n{same} of {known} tickets went where the author guessed. That is a smoke test, not a measurement.")


if __name__ == "__main__":
    main()
