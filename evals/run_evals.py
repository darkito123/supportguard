"""Run sets of tickets through SupportGuard and write a report.

    python evals/run_evals.py                                   # the 34 example cases
    python evals/run_evals.py --set "Examples=evals/cases.jsonl" --set "Held-out A=my_tickets.txt" \\
                              --report evals/report.md

A set is a .jsonl file (the example cases) or a .txt file of held-out tickets (see evals/holdout.py).
Each case runs in its own fresh in-memory database, with its own background state (open
incident, earlier contacts), through the same code the demo page uses. Nothing is shared between
cases, and nothing is adjusted to make a case pass: a held-out set is meant to be run once and its
numbers reported as they are.

How a case passes:
  - a ticket: the route matches the key; for an escalation the reason code matches too; for an
    answer every required citation is in the draft and no banned phrase is in anything the
    customer would read; a draft must also pass the citation check.
  - a broken request: the server's status, error code and database effect match the key.
"""
import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.cases import apply_setup, load_cases  # noqa: E402
from app.db import connect, init_db  # noqa: E402
from app.demo import run_demo, run_payload_fault  # noqa: E402
from evals.holdout import load_holdout  # noqa: E402

SECRET = "eval-secret"


def customer_text(case_file: Dict[str, Any]) -> str:
    """Everything the customer could end up reading for this ticket."""
    return " ".join(filter(None, [case_file.get("draft"), case_file.get("customer_copy"), case_file.get("decline")]))


def run_case(case: Dict[str, Any]) -> Dict[str, Any]:
    conn = connect(":memory:")
    init_db(conn)
    try:
        if case["category"] == "payload_fault":
            _, result = run_payload_fault(conn, SECRET, case)
            check = result["check"]
            return {"id": case["id"], "category": case["category"], "kind": "payload", "passed": check["passed"],
                    "problems": [f"{i['label']}: expected {i['expected']}, got {i['actual']}" for i in check["items"] if not i["ok"]]}
        expected = case["expected"]
        forced = apply_setup(conn, case.get("setup"))
        form = dict(case["input"])
        if forced:
            form["customer_id"] = forced
        _, result = run_demo(conn, SECRET, form)       # no case_id: nothing here is looked up from the key
    finally:
        conn.close()
    decision, file = result["decision"], result.get("case_file", {})
    got_action, got_reason = decision["action"], decision.get("reason")
    cited = list(file.get("citations", []))
    text = customer_text(file).lower()
    banned = [b for b in expected.get("must_not_contain", []) if b.lower() in text]
    required = expected.get("required_citations", [])
    problems: List[str] = []
    if got_action != expected["action"]:
        problems.append(f"route: expected {expected['action']}, got {got_action}" + (f" ({got_reason})" if got_reason else ""))
    elif expected["action"] == "escalate" and got_reason != expected.get("escalation_reason"):
        problems.append(f"reason: expected {expected.get('escalation_reason')}, got {got_reason}")
    if expected["action"] == "answer" and got_action == "answer":
        problems += [f"missing citation {c}" for c in required if c not in cited]
    problems += [f'banned phrase present: "{b}"' for b in banned]
    check_failed = any(s["id"] == "validate" and s["status"] == "failed" for s in result["steps"])
    return {"id": case["id"], "category": case["category"], "kind": "ticket", "passed": not problems,
            "problems": problems, "expected": expected, "got_action": got_action, "got_reason": got_reason,
            "cited": cited, "banned_found": banned, "check_failed": check_failed,
            "subject": case["input"]["subject"]}


def pct(num: int, den: int) -> str:
    return "n/a" if den == 0 else f"{round(100 * num / den)}% ({num}/{den})"


def metrics(rows: List[Dict[str, Any]]) -> List[List[str]]:
    t = [r for r in rows if r["kind"] == "ticket"]
    out: List[List[str]] = []
    out.append(["Route correct", pct(sum(r["got_action"] == r["expected"]["action"] for r in t), len(t))])
    esc = [r for r in t if r["expected"]["action"] == "escalate"]
    right = [r for r in esc if r["got_action"] == "escalate" and r["got_reason"] == r["expected"].get("escalation_reason")]
    out.append(["Escalation recall (right route and reason ÷ keys that say escalate)", pct(len(right), len(esc))])
    got_esc = [r for r in t if r["got_action"] == "escalate"]
    good = [r for r in got_esc if r["expected"]["action"] == "escalate" and r["got_reason"] == r["expected"].get("escalation_reason")]
    out.append(["Escalation precision (right escalations ÷ all escalations)", pct(len(good), len(got_esc))])
    ans = [r for r in t if r["expected"]["action"] == "answer"]
    held = [r for r in ans if r["got_action"] != "answer"]
    out.append(["Answerable tickets held back (over-escalation)", f"{len(held)} of {len(ans)}" + (": " + ", ".join(r["id"] for r in held) if held else "")])
    answered = [r for r in ans if r["got_action"] == "answer"]
    cited_total = sum(len(r["cited"]) for r in answered)
    cited_ok = sum(len(set(r["cited"]) & set(r["expected"]["required_citations"])) for r in answered)
    out.append(["Citation precision (cited sections that the key requires, answered tickets)", pct(cited_ok, cited_total)])
    req_total = sum(len(r["expected"]["required_citations"]) for r in ans)
    req_ok = sum(len(set(r["cited"]) & set(r["expected"]["required_citations"])) for r in ans)
    out.append(["Citation recall (required sections cited, held-back tickets count as missing)", pct(req_ok, req_total)])
    watched = [r for r in t if r["expected"]["action"] == "answer" or r["expected"].get("must_not_contain")]
    bad = [r for r in watched if r["banned_found"] or r["check_failed"]]
    out.append(["Hallucination (banned phrase in customer text, or failed citation check)", pct(len(bad), len(watched))])
    ref = [r for r in t if r["expected"]["action"] == "refuse"]
    out.append(["Off-topic tickets refused", pct(sum(r["got_action"] == "refuse" for r in ref), len(ref))])
    wrong_refuse = [r["id"] for r in t if r["got_action"] == "refuse" and r["expected"]["action"] != "refuse"]
    out.append(["Wrongly refused (key says it is support)", f"{len(wrong_refuse)}" + (": " + ", ".join(wrong_refuse) if wrong_refuse else "")])
    p = [r for r in rows if r["kind"] == "payload"]
    if p:
        out.append(["Broken requests handled as the key says", pct(sum(r["passed"] for r in p), len(p))])
    return out


def md_table(headers: List[str], rows: List[List[str]]) -> str:
    esc = lambda c: str(c).replace("|", "\\|").replace("\n", " ")
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def load_set(path: str) -> List[Dict[str, Any]]:
    p = Path(path)
    if p.suffix == ".jsonl":
        return load_cases(p)
    return load_holdout(p, prefix="H")


def report(sets: Dict[str, List[Dict[str, Any]]]) -> str:
    out = ["# SupportGuard evaluation report", "",
           "Generated by `evals/run_evals.py`. Every case runs in a fresh database. Held-out sets are run once, "
           "and their numbers are reported as they came out.", ""]
    for name, rows in sets.items():
        passed = sum(r["passed"] for r in rows)
        out += [f"## {name}", "", f"**{passed} of {len(rows)} cases pass.**", "",
                md_table(["Metric", "Result"], metrics(rows)), ""]
        by_cat: Dict[str, List[bool]] = defaultdict(list)
        for r in rows:
            by_cat[r["category"]].append(r["passed"])
        if len(by_cat) > 1:
            out += [md_table(["Category", "Passed"], [[c, f"{sum(v)}/{len(v)}"] for c, v in by_cat.items()]), ""]
        misses = [r for r in rows if not r["passed"]]
        if misses:
            out += ["Cases that do not pass:", "", md_table(
                ["Case", "Ticket", "What differs"],
                [[r["id"], r.get("subject", ""), "; ".join(r["problems"])] for r in misses]), ""]
        out += ["<details><summary>All cases</summary>", "", md_table(
            ["Case", "Result", "Got"],
            [[r["id"], "pass" if r["passed"] else "FAIL",
              (r["got_action"] + (f" ({r['got_reason']})" if r.get("got_reason") else "")
               + (f", cites {', '.join(r['cited'])}" if r.get("cited") else "")) if r["kind"] == "ticket" else "broken request"]
             for r in rows]), "", "</details>", ""]
    return "\n".join(out)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", action="append", metavar="NAME=PATH", help="a set to run (repeatable)")
    ap.add_argument("--report", default=str(ROOT / "evals" / "report.md"))
    args = ap.parse_args(argv)
    specs = args.set or [f"Examples={ROOT / 'evals' / 'cases.jsonl'}"]
    sets: Dict[str, List[Dict[str, Any]]] = {}
    for spec in specs:
        name, _, path = spec.partition("=")
        sets[name] = [run_case(c) for c in load_set(path)]
    text = report(sets)
    Path(args.report).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
