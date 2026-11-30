"""Tests for the drafter, the citation checker and the case file."""
import pytest

from app import triage
from app.cases import find_case, ticket_cases
from app.db import connect, init_db
from app.demo import run_demo
from app.draft import (CLOSING, DECLINE_TEXT, GREETING, MAX_SENTENCES, pick_sentences, section_texts,
                       split_sentences, write_draft)
from app.validator import validate_decline, validate_draft

SECRET = "test-secret"


@pytest.fixture()
def conn():
    c = connect(":memory:")
    init_db(c)
    yield c
    c.close()


def run(conn, case_id):
    case = find_case(case_id)
    return run_demo(conn, SECRET, {"case_id": case_id, **case["input"]})[1]


def good_draft(section_id="KB-204"):
    sentence = split_sentences(section_texts()[section_id])[0]
    return f"{GREETING}\n\n{sentence} [{section_id}]\n\n{CLOSING}"


# ---- the drafter -------------------------------------------------------------

def test_every_draft_sentence_is_copied_word_for_word_from_the_cited_section():
    sections = section_texts()
    draft = write_draft("How often does the calendar sync with Outlook?", "KB-204")
    body = draft[len(GREETING):-len(CLOSING)].strip()
    lines = body.splitlines()
    assert lines and all(line.endswith(" [KB-204]") for line in lines)
    for line in lines:
        assert line[: -len(" [KB-204]")] in sections["KB-204"]


def test_a_draft_uses_one_section_only_and_at_most_the_maximum_number_of_sentences():
    draft = write_draft("calendar sync outlook google providers changes minutes", "KB-204")
    assert set(__import__("re").findall(r"\[(KB-\d+)\]", draft)) == {"KB-204"}
    assert draft.count("[KB-204]") <= MAX_SENTENCES


def test_sentences_that_share_words_with_the_question_are_chosen_in_manual_order():
    text = "Alpha one. The reset link stays valid for 60 minutes. Gamma three. Reset link email arrives."
    picked = pick_sentences("My reset link email", text)
    assert picked == ["The reset link stays valid for 60 minutes.", "Reset link email arrives."]


def test_only_the_best_matching_sentences_are_kept_when_there_are_more_than_the_maximum():
    text = ("Reset link alpha beta. Reset one. Reset link alpha. Reset link two. Reset three.")
    picked = pick_sentences("reset link alpha beta", text)
    assert len(picked) == MAX_SENTENCES == 3
    assert picked == ["Reset link alpha beta.", "Reset link alpha.", "Reset link two."]


def test_when_no_sentence_matches_the_first_sentence_is_used():
    assert pick_sentences("zebra giraffe", "First one. Second one.") == ["First one."]


def test_the_greeting_and_closing_make_no_claim_about_orbitly_or_the_account():
    for text in (GREETING, CLOSING, DECLINE_TEXT):
        for banned in ("I have", "we have", "has been", "we will", "refund", "guarantee"):
            assert banned not in text


# ---- the checker, with hand-written bad drafts -----------------------------------

def test_a_good_draft_passes_and_reports_the_sections_it_cites():
    result = validate_draft(good_draft())
    assert result.ok and result.citations == ["KB-204"]


def test_the_drafters_own_output_passes_for_every_section_and_a_generic_question():
    for section_id in section_texts():
        assert validate_draft(write_draft("how does this work", section_id)).ok


def test_a_citation_to_a_section_that_does_not_exist_fails():
    sentence = split_sentences(section_texts()["KB-204"])[0]
    result = validate_draft(f"{GREETING}\n\n{sentence} [KB-999]\n\n{CLOSING}")
    assert not result.ok and "KB-999" in result.problems[0]


def test_a_real_sentence_cited_to_the_wrong_section_fails():
    sentence = split_sentences(section_texts()["KB-204"])[0]
    result = validate_draft(f"{GREETING}\n\n{sentence} [KB-205]\n\n{CLOSING}")
    assert not result.ok and "is not in KB-205" in result.problems[0]


def test_a_sentence_the_manual_does_not_contain_fails():
    result = validate_draft(f"{GREETING}\n\nChanges appear instantly. [KB-204]\n\n{CLOSING}")
    assert not result.ok and "Changes appear instantly" in result.problems[0]


def test_one_changed_number_is_enough_to_fail():
    sentence = split_sentences(section_texts()["KB-204"])[1].replace("15 minutes", "5 minutes")
    assert "5 minutes" in sentence
    result = validate_draft(f"{GREETING}\n\n{sentence} [KB-204]\n\n{CLOSING}")
    assert not result.ok


def test_text_after_the_last_citation_fails():
    result = validate_draft(good_draft() .replace(f"\n\n{CLOSING}", f" We will fix it today.\n\n{CLOSING}"))
    assert not result.ok and any("without a citation" in p for p in result.problems)


def test_an_uncited_extra_sentence_inside_a_cited_block_fails():
    sentences = split_sentences(section_texts()["KB-204"])
    draft = f"{GREETING}\n\n{sentences[0]} We also refund mistakes. [KB-204]\n\n{CLOSING}"
    assert not validate_draft(draft).ok


def test_a_draft_with_no_citation_at_all_fails():
    result = validate_draft(f"{GREETING}\n\nSync takes a while.\n\n{CLOSING}")
    assert not result.ok and any("cites no section" in p for p in result.problems)


def test_an_empty_citation_fails():
    assert not validate_draft(f"{GREETING}\n\n[KB-204]\n\n{CLOSING}").ok


def test_a_draft_without_the_standard_greeting_or_closing_fails_and_says_which():
    no_greeting = validate_draft(good_draft().replace(GREETING, "Hi!"))
    assert not no_greeting.ok and any("greeting" in p for p in no_greeting.problems)
    no_closing = validate_draft(good_draft().replace(CLOSING, "Bye"))
    assert not no_closing.ok and any("closing" in p for p in no_closing.problems)
    # a correct greeting and closing alone do not make a draft acceptable, and do not hide a bad sentence
    assert validate_draft(good_draft()).problems == []


def test_the_checker_can_be_given_another_manual():
    sections = {"KB-1": "The sky is blue. Water is wet."}
    assert validate_draft(f"{GREETING}\n\nThe sky is blue. [KB-1]\n\n{CLOSING}", sections).ok
    assert not validate_draft(f"{GREETING}\n\nThe sky is blue. [KB-204]\n\n{CLOSING}", sections).ok


def test_a_decline_must_not_cite_the_manual():
    assert validate_decline(DECLINE_TEXT).ok
    assert not validate_decline(DECLINE_TEXT + " See [KB-101]").ok


# ---- the pipeline ----------------------------------------------------------------

def test_a_draft_that_fails_the_check_becomes_an_escalation_with_no_draft(conn, monkeypatch):
    monkeypatch.setattr(triage, "write_draft", lambda question, section_id:
                        f"{GREETING}\n\nChanges appear instantly. [KB-204]\n\n{CLOSING}")
    result = run(conn, "AC-01")
    steps = {s["id"]: s for s in result["steps"]}
    assert steps["validate"]["status"] == "failed"
    assert result["decision"]["action"] == "escalate" and result["decision"]["reason"] == "LOW_CONFIDENCE"
    case = result["case_file"]
    assert case["action"] == "escalate" and "draft" not in case
    assert any("citation check" in line for line in case["brief"])


def test_every_stage_is_built_and_an_escalation_skips_draft_and_validate(conn):
    result = run(conn, "ME-01")
    statuses = {s["id"]: s["status"] for s in result["steps"]}
    assert statuses["draft"] == "skipped" and statuses["validate"] == "skipped"
    assert statuses["handoff"] == "done"
    assert "not_built" not in statuses.values()


def test_an_answer_case_file_has_the_draft_the_section_and_a_passed_check(conn):
    case = run(conn, "AC-02")["case_file"]
    assert case["action"] == "answer" and case["citations"] == ["KB-205"]
    assert case["draft"].startswith(GREETING) and case["draft"].endswith(CLOSING)
    assert [s["id"] for s in case["sections"]] == ["KB-205"]
    assert case["check"] == {"ok": True, "problems": []}


def test_an_escalation_case_file_has_the_reason_its_evidence_and_no_draft(conn):
    case = run(conn, "ME-04")["case_file"]
    assert case["action"] == "escalate" and "draft" not in case
    assert case["reason"]["code"] == "BILLING_DISPUTE"
    assert "money" in case["reason"]["why"].lower()
    assert case["evidence"] and case["evidence"][0]["reason"] == "BILLING_DISPUTE"
    assert case["ticket"]["subject"]


def test_an_escalation_for_low_confidence_lists_the_closest_sections_but_says_they_are_not_an_answer(conn):
    case = run(conn, "HT-01")["case_file"]
    assert case["reason"]["code"] == "LOW_CONFIDENCE" and len(case["sections"]) >= 1
    assert any("not a confirmed answer" in line for line in case["brief"])


def test_a_refusal_case_file_has_a_decline_and_cites_nothing(conn):
    refused = [c for c in ticket_cases() if c["expected"]["action"] == "refuse"]
    assert refused
    for c in refused:
        case = run(conn, c["id"])["case_file"]
        assert case["action"] == "refuse" and case["decline"] == DECLINE_TEXT
        assert case["sections"] == [] and "[KB-" not in case["decline"]


def test_history_in_the_case_file_shows_the_repeat_contacts(conn):
    assert run(conn, "ME-08")["case_file"]["history"]["earlier contacts, same topic, 7 days"] == 3


def test_every_example_routed_to_answer_has_its_required_citations_and_none_of_its_banned_phrases(conn):
    answered = 0
    for c in ticket_cases():
        result = run(conn, c["id"])
        if result["decision"]["action"] != "answer":
            continue
        answered += 1
        draft = result["case_file"]["draft"].lower()
        for needed in c["expected"].get("required_citations", []):
            assert needed in result["case_file"]["citations"], c["id"]
        for banned in c["expected"].get("must_not_contain", []):
            assert banned.lower() not in draft, c["id"]
    assert answered == 8


# ---- the answer-key box on the page now grades the draft too ---------------------------

def test_the_key_check_for_an_answer_also_grades_citations_and_banned_phrases(conn):
    check = run(conn, "AC-01")["check"]
    labels = [i["label"] for i in check["items"]]
    assert labels == ["Route", "Cites KB-204", 'Does not say "real-time"', 'Does not say "instantly"']
    assert check["passed"] and all(i["ok"] for i in check["items"])


def test_a_missing_required_citation_or_a_banned_phrase_makes_the_key_check_fail():
    from app.cases import compare_with_key
    case = find_case("AC-01")
    decision = {"action": "answer", "reason": None}
    base = {"action": "answer", "draft": "Changes appear instantly. [KB-204]", "citations": ["KB-204"]}
    banned = compare_with_key(case, decision, base)
    assert not banned["passed"] and [i["ok"] for i in banned["items"]] == [True, True, True, False]
    missing = compare_with_key(case, decision, {**base, "draft": "fine", "citations": ["KB-205"]})
    assert not missing["passed"] and missing["items"][1]["actual"] == "no"


def test_a_key_that_says_answer_fails_when_the_program_escalated_even_without_a_draft():
    from app.cases import compare_with_key
    result = compare_with_key(find_case("AC-06"), {"action": "escalate", "reason": "LOW_CONFIDENCE"}, {"action": "escalate"})
    assert not result["passed"] and len(result["items"]) == 1


# ---- customer copy, what to ask for, decline wording --------------------------------------

def test_the_customer_copy_has_no_citation_markers_and_keeps_every_sentence(conn):
    from app.draft import customer_copy
    case = run(conn, "AC-02")["case_file"]
    copy = case["customer_copy"]
    assert "[KB-" not in copy and copy.startswith(GREETING) and copy.endswith(CLOSING)
    for line in case["draft"][len(GREETING):-len(CLOSING)].strip().splitlines():
        assert line.replace(" [KB-205]", "") in copy
    assert case["draft"] != copy                     # the agent still sees the markers
    assert customer_copy(good_draft()).count("[") == 0


def test_only_an_answer_has_a_customer_copy(conn):
    assert "customer_copy" not in run(conn, "ME-04")["case_file"]


def test_an_escalation_says_what_to_ask_the_customer_for_and_nothing_extra(conn):
    billing = run(conn, "ME-04")["case_file"]
    assert billing["ask_for"] and "invoice" in billing["ask_for"][0].lower()
    assert run(conn, "ME-01")["case_file"]["ask_for"] == []          # SECURITY: a person verifies first
    low = run(conn, "HT-01")["case_file"]["ask_for"]
    assert len(low) == 2 and "screenshot" in low[1]


def test_every_reason_with_a_list_of_questions_is_a_real_reason_code():
    from app.company import load_company, reason_by_code
    from app.handoff import ASK_FOR
    assert set(ASK_FOR) <= set(reason_by_code(load_company()))


def test_the_decline_says_what_the_desk_can_help_with_and_blames_nobody():
    assert "schedules" in DECLINE_TEXT and "glad to help" in DECLINE_TEXT
    for bad in ("not able", "cannot", "can't", "unable", "sorry"):
        assert bad not in DECLINE_TEXT.lower()


def test_the_style_guide_exists_and_names_no_employer_terms():
    from pathlib import Path
    text = (Path(__file__).resolve().parent.parent / "docs" / "style_guide.md").read_text(encoding="utf-8").lower()
    for term in ("mercedes", "back desk", "front desk", "n-level", "tr_00", "workshop", "vehicle"):
        assert term not in text


def test_the_customer_copy_reads_as_one_paragraph_between_greeting_and_closing(conn):
    copy = run(conn, "AC-02")["case_file"]["customer_copy"]
    body = copy[len(GREETING):-len(CLOSING)].strip()
    assert "\n" not in body and body.count(".") >= 2
