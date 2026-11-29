"""Print the category and component the classifier gives each eval ticket.

Usage:  python scripts/classify_cases.py

This is for HUMAN REVIEW: read the table and mark anything that looks wrong. Do not tune
the keywords until the table looks right: that would overfit the 34 cases.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.classifier import classify  # noqa: E402


def main() -> None:
    print(f"{'id':6} {'category':14} {'component':14} subject")
    for line in (ROOT / "evals" / "cases.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        ticket = case["input"]
        if "subject" not in ticket:  # payload_fault cases are broken payloads, not tickets
            continue
        result = classify(ticket["subject"], ticket["body"])
        print(f"{case['id']:6} {str(result.category):14} {str(result.component):14} {ticket['subject']}")


if __name__ == "__main__":
    main()
