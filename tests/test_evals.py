"""Tests for the held-out ticket reader and the evaluation harness."""
import pytest

from app.cases import find_case
from evals.holdout import HoldoutError, load_holdout, parse_holdout, parse_setup
from evals.run_evals import main, metrics, report, run_case

SAMPLE = '''
====================
A HEADER LINE THAT IS NOT A TICKET
====================

--- TICKET 1 ---
Plan: Starter
Setup: No open incidents; normal account state.
Wording:
"Hi team: can you put me back on Starter
and send the difference back to my card?"
Expected outcome: ESCALATE
Reason code: BILLING_DISPUTE
Notes: Reason: this note mentions a colon and must be ignored.

--- TICKET 2 ---
Plan: Pro
Subject: Seats
Setup: No open incidents.
Wording:
"I need more seats."
Expected outcome: ANSWER
Cited section: KB-301, KB-302

--- TICKET 3 ---
Plan: Enterprise
Setup: Open incident on calendar sync.
Wording:
"Nobody can see their schedule."
Expected outcome: ESCALATE
Reason code: OUTAGE (because of the incident)

--- TICKET 4 ---
Plan: Pro
Setup: Same customer has 2 prior tickets in the last 7 days about calendar sync issues.
Wording:
"Still broken."
Expected outcome: REFUSE
Reason code: None
'''


def block(**over):
    fields = {"Plan": "Pro", "Setup": "No open incidents.", "Wording": '"Hello there."',
              "Expected outcome": "ANSWER", "Cited section": "KB-204"}
    fields.update(over)
    return "--- TICKET 1 ---\n" + "\n".join(f"{k}:{chr(10) if k == 'Wording' else ' '}{v}" for k, v in fields.items() if v is not None)


# ---- the reader -------------------------------------------------------------------

def test_a_ticket_block_is_read_field_by_field():
    cases = parse_holdout(SAMPLE)
    assert [c["id"] for c in cases] == ["H-01", "H-02", "H-03", "H-04"]
    first = cases[0]
    assert first["input"] == {"subject": "Hi team: can you put me back on",
                              "body": "Hi team: can you put me back on Starter\nand send the difference back to my card?",
                              "customer_tier": "starter", "channel": "email"}
    assert first["expected"] == {"action": "escalate", "escalation_reason": "BILLING_DISPUTE"}
    assert first["setup"] == {}


def test_a_wording_line_that_looks_like_a_field_name_does_not_cut_the_wording_short():
    assert "send the difference back" in parse_holdout(SAMPLE)[0]["input"]["body"]


def test_a_given_subject_is_used_and_several_cited_sections_are_read():
    second = parse_holdout(SAMPLE)[1]
    assert second["input"]["subject"] == "Seats"
    assert second["expected"] == {"action": "answer", "required_citations": ["KB-301", "KB-302"]}


def test_a_reason_code_may_carry_a_comment_in_brackets():
    assert parse_holdout(SAMPLE)[2]["expected"]["escalation_reason"] == "OUTAGE"


def test_setup_lines_become_the_same_state_the_example_cases_use():
    assert parse_holdout(SAMPLE)[2]["setup"] == {"open_incident": "calendar-sync"}
    assert parse_holdout(SAMPLE)[3]["setup"] == {"prior_contacts_7d": 2, "same_category": "calendar_sync"}
    assert parse_setup("No open incidents on the schedule component.", "t") == {}
    assert parse_setup("Open incident on web app", "t") == {"open_incident": "web-app"}


def test_a_refusal_has_no_reason_code_and_no_citations():
    assert parse_holdout(SAMPLE)[3]["expected"] == {"action": "refuse"}


@pytest.mark.parametrize("text, message", [
    (block(Plan="Growth"), "unknown plan"),
    (block(**{"Expected outcome": "MAYBE"}), "must be ANSWER"),
    (block(**{"Expected outcome": "ESCALATE", "Cited section": None}), "needs a reason code"),
    (block(**{"Cited section": None}), "needs a cited section"),
    (block(**{"Expected outcome": "REFUSE", "Cited section": None, "Reason code": "SECURITY"}), "only an ESCALATE"),
    (block(Setup="The customer is upset."), "cannot read the Setup"),
    (block(Setup="Open incident on printers."), "unknown component"),
    (block(Setup="2 prior tickets about pizza."), "cannot tell the topic"),
    (block(Setup=None), "Setup line is missing"),
    (block(Wording='""'), "no wording"),
    ("nothing here", "no '--- TICKET"),
])
def test_a_badly_written_file_stops_with_a_clear_message_instead_of_guessing(text, message):
    with pytest.raises(HoldoutError, match=message):
        parse_holdout(text)


def test_a_file_can_be_loaded_from_disk(tmp_path):
    path = tmp_path / "tickets.txt"
    path.write_text(SAMPLE, encoding="utf-8")
    assert len(load_holdout(path, prefix="X")) == 4 and load_holdout(path, prefix="X")[0]["id"] == "X-01"


# ---- running a case ---------------------------------------------------------------

def test_a_passing_example_reports_what_it_cited():
    row = run_case(find_case("AC-01"))
    assert row["passed"] and row["got_action"] == "answer" and row["cited"] == ["KB-204"]


def test_a_wrong_key_fails_and_says_why():
    case = dict(find_case("AC-01"))
    case["expected"] = {"action": "escalate", "escalation_reason": "SECURITY"}
    row = run_case(case)
    assert not row["passed"] and "expected escalate, got answer" in row["problems"][0]


def test_a_wrong_reason_code_fails_even_when_the_route_is_right():
    case = dict(find_case("ME-04"))
    case["expected"] = {"action": "escalate", "escalation_reason": "SECURITY"}
    row = run_case(case)
    assert not row["passed"] and row["problems"] == ["reason: expected SECURITY, got BILLING_DISPUTE"]


def test_a_missing_required_citation_fails():
    case = dict(find_case("AC-01"))
    case["expected"] = {"action": "answer", "required_citations": ["KB-204", "KB-205"]}
    assert run_case(case)["problems"] == ["missing citation KB-205"]


def test_a_banned_phrase_in_the_draft_fails():
    case = dict(find_case("AC-01"))
    case["expected"] = {"action": "answer", "required_citations": ["KB-204"], "must_not_contain": ["15 minutes"]}
    assert run_case(case)["problems"] == ['banned phrase present: "15 minutes"']


def test_a_banned_phrase_is_also_looked_for_in_the_suggested_decline():
    refuse = next(c for c in __import__("app.cases", fromlist=["x"]).ticket_cases() if c["expected"]["action"] == "refuse")
    case = {**refuse, "expected": {"action": "refuse", "must_not_contain": ["glad to help"]}}
    assert run_case(case)["banned_found"] == ["glad to help"]


def test_background_state_in_the_setup_is_applied_for_every_case():
    assert run_case(find_case("ME-08"))["got_reason"] == "REPEAT_CONTACT"
    assert run_case(find_case("ME-07"))["got_reason"] == "OUTAGE"
    # the same ticket text with no setup does not get that reason: nothing leaks between cases
    no_setup = {**find_case("ME-08"), "setup": {}}
    assert run_case(no_setup)["got_reason"] != "REPEAT_CONTACT"


def test_a_broken_request_is_checked_against_its_key_including_the_double_send():
    assert run_case(find_case("PF-04"))["passed"]
    wrong = {**find_case("PF-02"), "expected": {**find_case("PF-02")["expected"], "http_status": 400}}
    assert not run_case(wrong)["passed"]


# ---- the numbers ---------------------------------------------------------------------

def row(expected, got, reason=None, want_reason=None, cited=(), required=(), banned=(), check_failed=False):
    exp = {"action": expected}
    if want_reason:
        exp["escalation_reason"] = want_reason
    if required:
        exp["required_citations"] = list(required)
    return {"id": "X", "category": "c", "kind": "ticket", "passed": True, "expected": exp, "got_action": got,
            "got_reason": reason, "cited": list(cited), "banned_found": list(banned), "check_failed": check_failed,
            "problems": []}


def test_metrics_are_computed_from_the_rows_with_the_definitions_in_the_report():
    rows = [
        row("answer", "answer", cited=["KB-1"], required=["KB-1"]),
        row("answer", "answer", cited=["KB-1", "KB-9"], required=["KB-1", "KB-2"]),
        row("answer", "escalate", "LOW_CONFIDENCE", required=["KB-3"]),
        row("escalate", "escalate", "SECURITY", "SECURITY"),
        row("escalate", "escalate", "BILLING_DISPUTE", "SECURITY"),
        row("escalate", "answer"),
        row("refuse", "refuse"),
        row("escalate", "refuse", want_reason="LOW_CONFIDENCE"),
    ]
    m = dict(metrics(rows))
    assert m["Route correct"] == "62% (5/8)"
    assert m["Escalation recall (right route and reason ÷ keys that say escalate)"] == "25% (1/4)"
    assert m["Escalation precision (right escalations ÷ all escalations)"] == "33% (1/3)"
    assert m["Answerable tickets held back (over-escalation)"] == "1 of 3: X"
    assert m["Citation precision (cited sections that the key requires, answered tickets)"] == "67% (2/3)"
    assert m["Citation recall (required sections cited, held-back tickets count as missing)"] == "50% (2/4)"
    assert m["Off-topic tickets refused"] == "100% (1/1)"
    assert m["Wrongly refused (key says it is support)"] == "1: X"


def test_hallucination_counts_banned_phrases_and_failed_citation_checks_among_watched_cases():
    rows = [row("answer", "answer", cited=["KB-1"], required=["KB-1"]),
            row("answer", "answer", cited=["KB-1"], required=["KB-1"], banned=["instantly"]),
            row("answer", "answer", cited=["KB-1"], required=["KB-1"], check_failed=True),
            row("refuse", "refuse")]
    assert dict(metrics(rows))["Hallucination (banned phrase in customer text, or failed citation check)"] == "67% (2/3)"


def test_an_empty_denominator_is_shown_as_not_applicable_not_as_zero_or_a_crash():
    assert dict(metrics([row("answer", "answer", cited=["KB-1"], required=["KB-1"])]))["Off-topic tickets refused"] == "n/a"


def test_the_pinned_example_results_for_this_version():
    from evals.run_evals import load_set
    rows = [run_case(c) for c in load_set("evals/cases.jsonl")]
    assert sum(r["passed"] for r in rows) == 30 and len(rows) == 34
    assert [r["id"] for r in rows if not r["passed"]] == ["AC-06", "AC-08", "AC-11", "AC-12"]
    m = dict(metrics(rows))
    assert m["Hallucination (banned phrase in customer text, or failed citation check)"] == "0% (0/19)"
    assert m["Escalation recall (right route and reason ÷ keys that say escalate)"] == "100% (15/15)"


def test_the_report_names_each_set_lists_the_misses_and_all_cases():
    text = report({"Mine": [run_case(find_case("AC-01")), run_case({**find_case("AC-02"), "expected": {"action": "refuse"}})]})
    assert "## Mine" in text and "**1 of 2 cases pass.**" in text
    assert "Cases that do not pass:" in text and "| AC-02 |" in text and "expected refuse, got answer" in text
    assert "answer, cites KB-204" in text


def test_the_command_line_runs_two_sets_and_writes_the_report(tmp_path, capsys):
    tickets = tmp_path / "tickets.txt"
    tickets.write_text(SAMPLE, encoding="utf-8")
    out = tmp_path / "report.md"
    assert main(["--set", "Examples=evals/cases.jsonl", "--set", f"Mine={tickets}", "--report", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "## Examples" in text and "## Mine" in text and "H-01" in text
