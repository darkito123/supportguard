"""Show, for every example ticket, whether the manual search says the manual covers it.

Usage:  python scripts/coverage_report.py

Only two groups have a clear expectation here:
  answer_cited        the manual covers the question  -> should be "covered"
  hallucination_trap  the manual does not cover it    -> should be "NOT covered"
The other groups are decided by the escalation rules, so coverage is shown but not judged.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.cases import ticket_cases  # noqa: E402
from app.retrieval import default_index  # noqa: E402


def main() -> None:
    index = default_index()
    kept = held = traps_held = traps = answerable = 0
    for case in ticket_cases():
        question = case["input"]["subject"] + " " + case["input"]["body"]
        hits = index.search(question)
        cov = index.check_coverage(question, hits)
        group = case["category"]
        verdict = "covered" if cov.covered else "NOT covered"
        flag = ""
        if group == "answer_cited":
            answerable += 1
            kept += cov.covered
            flag = "" if cov.covered else "  <-- answerable ticket held back"
        elif group == "hallucination_trap":
            traps += 1
            traps_held += not cov.covered
            flag = "" if not cov.covered else "  <-- TRAP ANSWERED"
        print(f"{case['id']:6} {verdict:12} best={hits[0].id} score={hits[0].score:5.1f} "
              f"unknown={cov.unknown}{flag}")
    print()
    print(f"Answerable tickets kept: {kept}/{answerable}")
    print(f"Traps held back:         {traps_held}/{traps}")


if __name__ == "__main__":
    main()
