"""Tests for the company page, the manual reader and the broken-request demo."""
import json
import re
from pathlib import Path

import pytest

from app.cases import cases_view, explain_case, find_case, load_cases, ticket_cases
from app.company import load_company, overview, reason_by_code
from app.db import connect, init_db
from app.demo import run_demo
from app.kb import GROUPS, load_articles, titles

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
SECRET = "test-secret"


@pytest.fixture()
def conn():
    c = connect(":memory:")
    init_db(c)
    yield c
    c.close()


# ---- the manual parser ----

def test_parser_finds_exactly_the_sections_listed_in_the_readme():
    in_readme = re.findall(r"^\| (KB-\d+) \|", README, flags=re.M)
    found = [a["id"] for a in load_articles()["articles"]]
    assert len(found) == 15
    assert found == in_readme


def test_every_section_has_a_title_a_group_and_text():
    for a in load_articles()["articles"]:
        assert a["title"].strip(), a["id"]
        assert a["group"] in GROUPS.values(), a["id"]
        assert a["paragraphs"] and all(p.strip() for p in a["paragraphs"]), a["id"]


def test_paragraphs_are_joined_into_single_lines():
    kb102 = next(a for a in load_articles()["articles"] if a["id"] == "KB-102")
    assert len(kb102["paragraphs"]) == 2
    assert all("\n" not in p for p in kb102["paragraphs"])


def test_intro_is_kept_and_does_not_contain_the_file_title():
    intro = load_articles()["intro"]
    assert intro and "Orbitly product manual" not in " ".join(intro)


# ---- the company file ----

def test_reason_codes_in_company_file_match_the_readme_table():
    in_readme = set(re.findall(r"^\| `([A-Z_]+)` \|", README, flags=re.M))
    in_company = {r["code"] for r in load_company()["reasons"]}
    assert in_company == in_readme


def test_company_file_does_not_answer_any_hallucination_trap():
    """The company page is public. It must not state what the manual deliberately leaves out."""
    text = (ROOT / "data" / "company.json").read_text(encoding="utf-8").lower()
    for word in ["icloud", "apple", "offline", "nonprofit", "graphql", "uptime", "frankfurt", "discount", "99."]:
        assert word not in text, word
    assert not re.search(r"\bsla\b", text)
    for case in load_cases():
        for phrase in case["expected"].get("must_not_contain", []):
            assert phrase.lower() not in text, f"{case['id']}: company file contains {phrase!r}"


def test_roles_and_plans_only_point_at_real_manual_sections():
    company = load_company()
    known = set(titles())
    assert {x["ref"] for x in company["roles"] + company["plans"]} <= known


# ---- the plain-language answer key ----

def test_every_case_gets_a_headline_and_a_reason_for_it():
    views = cases_view()
    assert len(views) == 34
    for case in views:
        assert case["plain"]["headline"].strip(), case["id"]
        assert case["plain"]["why"].strip(), case["id"]


def test_every_case_has_a_label_for_the_dropdown():
    labels = {c["id"]: c["plain"]["label"] for c in cases_view()}
    assert labels["AC-01"] == "Calendar not updating"
    assert labels["PF-04"] == "Same event sent twice (HTTP 200)"
    assert all(len(v) < 60 for v in labels.values())


def test_every_ticket_case_has_its_own_written_why():
    for case in ticket_cases():
        assert len(case.get("why", "")) > 40, case["id"]


def test_every_expected_reason_code_has_a_definition():
    defined = reason_by_code(load_company())
    for case in load_cases():
        code = case["expected"].get("escalation_reason")
        if code:
            assert code in defined, f"{case['id']}: {code}"


def test_every_required_citation_resolves_to_a_title():
    known = titles()
    for case in cases_view():
        for cite in case["plain"]["cites"]:
            assert cite["title"] == known[cite["id"]]


def test_a_new_case_without_a_written_why_falls_back_to_the_reason_definition():
    case = {"id": "X-1", "category": "must_escalate", "input": {}, "expected": {"action": "escalate", "escalation_reason": "SECURITY"}}
    plain = explain_case(case)
    assert "SECURITY" in plain["headline"]
    assert plain["why"] == reason_by_code(load_company())["SECURITY"]["why"]


def test_background_is_described_in_words():
    me08 = explain_case(find_case("ME-08"))
    assert "3 times" in me08["background"] and "calendar sync" in me08["background"]
    assert explain_case(find_case("AC-01"))["background"] is None


# ---- the overview the first two tabs read ----

def test_overview_links_each_section_to_the_examples_answered_from_it(conn):
    data = overview(conn, load_cases())
    kb204 = next(a for a in data["manual"]["articles"] if a["id"] == "KB-204")
    assert "AC-01" in kb204["cited_by"]
    kb201 = next(a for a in data["manual"]["articles"] if a["id"] == "KB-201")
    assert kb201["cited_by"] == []


def test_overview_shows_an_open_incident_on_the_right_part(conn):
    conn.execute("INSERT INTO incidents (component, status, opened_at) VALUES ('api', 'open', '2026-11-29T10:00:00+00:00')")
    conn.commit()
    parts = {c["id"]: c for c in overview(conn, [])["company"]["components"]}
    assert parts["api"]["status"] == "incident" and parts["api"]["since"].startswith("2026-11-29")
    assert parts["web-app"]["status"] == "operational"


def test_overview_counts_tickets_per_customer(conn):
    conn.execute("INSERT INTO customers VALUES ('C-1', 'Test Co', 'pro', 'active', '2026-01-01')")
    run_demo(conn, SECRET, {"subject": "Hi", "body": "Hello", "customer_tier": "pro", "channel": "email", "customer_id": "C-1"})
    customers = overview(conn, [])["customers"]
    assert customers == [{"customer_id": "C-1", "name": "Test Co", "plan": "pro", "state": "active", "tickets": 1}]


# ---- the broken requests ----

@pytest.mark.parametrize("case_id", ["PF-01", "PF-02", "PF-03", "PF-04"])
def test_each_broken_request_gets_the_answer_the_key_expects(conn, case_id):
    status, result = run_demo(conn, SECRET, {"case_id": case_id})
    assert status == 200
    assert result["check"]["available"] and result["check"]["passed"], result["check"]


def test_the_duplicate_case_can_be_run_again_and_again(conn):
    for _ in range(3):
        _, result = run_demo(conn, SECRET, {"case_id": "PF-04"})
        assert result["check"]["passed"]
        assert [s["summary"].split(" - ")[0] for s in result["steps"]] == ["HTTP 201 stored", "HTTP 200 DUPLICATE_EVENT"]
    assert conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 3  # one ticket per run, never two


def test_broken_requests_store_nothing(conn):
    for case_id in ["PF-01", "PF-02", "PF-03"]:
        run_demo(conn, SECRET, {"case_id": case_id})
    assert conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 0


def test_the_unsigned_case_really_leaves_the_signature_out(conn):
    _, result = run_demo(conn, SECRET, {"case_id": "PF-03"})
    assert "none" in result["steps"][0]["details"]["signature sent"]
    _, signed = run_demo(conn, SECRET, {"case_id": "PF-02"})
    assert signed["steps"][0]["details"]["signature sent"].startswith("sha256=")


def test_an_unedited_example_is_compared_with_its_key(conn):
    form = {"case_id": "AC-01", **find_case("AC-01")["input"]}
    _, result = run_demo(conn, SECRET, form)
    assert result["check"]["available"] and result["check"]["passed"]
    assert [i["label"] for i in result["check"]["items"]] == ["Route", "Cites KB-204", 'Does not say "real-time"', 'Does not say "instantly"']


def test_an_escalation_is_compared_on_route_and_reason_code(conn):
    form = {"case_id": "ME-04", **find_case("ME-04")["input"]}
    _, result = run_demo(conn, SECRET, form)
    assert [i["label"] for i in result["check"]["items"]] == ["Route", "Reason code"]
    assert result["check"]["passed"]


def test_a_wrong_decision_is_shown_as_a_mismatch(conn):
    """AC-06 is a known miss (the manual lacks the word 'lisbon'): the page must say so, not hide it."""
    form = {"case_id": "AC-06", **find_case("AC-06")["input"]}
    _, result = run_demo(conn, SECRET, form)
    assert result["check"]["available"] and not result["check"]["passed"]
    assert result["decision"]["action"] == "escalate" and result["decision"]["reason"] == "LOW_CONFIDENCE"


def test_an_edited_example_or_own_ticket_has_no_key_to_compare_with(conn):
    edited = {"case_id": "AC-01", **find_case("AC-01")["input"], "body": "something else entirely"}
    assert run_demo(conn, SECRET, edited)[1]["check"]["available"] is False
    own = {"subject": "Hi", "body": "How do I export to CSV?", "customer_tier": "pro", "channel": "email"}
    assert run_demo(conn, SECRET, own)[1]["check"]["available"] is False


# ---- the page ----

def test_page_has_three_tabs_and_reads_the_two_data_routes():
    page = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
    for needle in ['href="#/company"', 'href="#/manual"', 'href="#/triage"', "/api/overview", "/api/cases"]:
        assert needle in page, needle


def test_company_file_is_valid_json_with_all_sections():
    data = json.loads((ROOT / "data" / "company.json").read_text(encoding="utf-8"))
    for key in ["name", "about", "roles", "plans", "components", "actions", "reasons", "door_errors", "glossary"]:
        assert data[key], key
    assert all(e["label"] for e in data["door_errors"])
