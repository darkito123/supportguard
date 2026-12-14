"""Tests for the manual search (BM25) and the coverage check.

Most tests use a tiny invented manual so each behaviour can be checked on its own. The last
group checks the real manual against the example cases.
"""
import pytest

from app.cases import ticket_cases
from app.retrieval import MIN_SCORE, Index, default_index, terms

TINY = [
    {"id": "KB-1", "title": "Calendar sync", "paragraphs": ["Calendars sync every 15 minutes with Google."]},
    {"id": "KB-2", "title": "Invoices", "paragraphs": ["Owners download invoices from the billing page."]},
    {"id": "KB-3", "title": "Long section",
     "paragraphs": ["Many words about many things. " * 30 + "Calendar appears once here."]},
]


@pytest.fixture()
def tiny():
    return Index(TINY, min_score=1.0)  # three tiny sections give small scores, so a lower bar


# ---- reading words ----

def test_words_are_lowercased_stemmed_and_stopwords_dropped():
    assert [stem for stem, _ in terms("The Calendars are syncing")] == ["calendar", "sync"]


def test_a_contraction_tail_is_not_a_word():
    assert [w for _, w in terms("We're sure they can't")] == ["sure"]
    assert [w for _, w in terms("it’s I’ve")] == []  # curly apostrophes too


def test_filler_words_are_only_dropped_when_asked():
    assert "never" in [w for _, w in terms("never syncs")]
    assert "never" not in [w for _, w in terms("never syncs", drop_filler=True)]


def test_filler_is_matched_after_stemming():
    assert terms("it says", drop_filler=True) == []  # "says" -> "say", a filler word


def test_generic_ticket_words_are_filler_not_topics():
    assert terms("A question from our employees, staff and people", drop_filler=True) == []


def test_a_plain_question_with_a_generic_subject_word_is_still_covered():
    cov = default_index().check_coverage("Calendar question. How often does the calendar sync?")
    assert cov.covered, cov


# ---- BM25 ranking ----

def test_the_section_about_the_topic_ranks_first(tiny):
    assert tiny.search("how do I download an invoice")[0].id == "KB-2"
    assert tiny.search("calendar sync problem")[0].id == "KB-1"


def test_a_word_in_the_title_beats_one_buried_in_a_long_section(tiny):
    ranked = [h.id for h in tiny.search("calendar", k=3)]
    assert ranked.index("KB-1") < ranked.index("KB-3")


def test_a_word_in_the_title_counts_extra():
    articles = [
        {"id": "Z", "title": "Zebra", "paragraphs": ["alpha beta gamma"]},
        {"id": "A", "title": "Other", "paragraphs": ["zebra beta gamma"]},
    ]
    assert Index(articles).search("zebra")[0].id == "Z"  # without the boost the tie would go to "A"


def test_a_shorter_section_beats_a_longer_one_with_the_same_word_count():
    articles = [
        {"id": "LONG", "title": "Aaa", "paragraphs": ["zebra " + "filler " * 60]},
        {"id": "SHORT", "title": "Bbb", "paragraphs": ["zebra filler"]},
    ]
    assert Index(articles).search("zebra")[0].id == "SHORT"


def test_a_rare_word_counts_for_more_than_a_common_one():
    articles = [
        {"id": "A", "title": "Alpha", "paragraphs": ["common common zebra"]},
        {"id": "B", "title": "Beta", "paragraphs": ["common common"]},
        {"id": "C", "title": "Gamma", "paragraphs": ["common"]},
    ]
    index = Index(articles)
    assert index._idf("zebra") > index._idf("common")
    assert index.search("zebra common")[0].id == "A"


def test_hits_list_the_question_words_they_matched(tiny):
    hit = tiny.search("does google calendar sync?")[0]
    assert hit.id == "KB-1" and {"calendar", "sync", "google"} <= set(hit.matched)


def test_no_matching_word_gives_a_zero_score(tiny):
    assert tiny.search("zebra")[0].score == 0.0


def test_ties_are_broken_by_section_id_so_results_are_stable(tiny):
    assert [h.id for h in tiny.search("zebra", k=3)] == ["KB-1", "KB-2", "KB-3"]


# ---- coverage ----

def test_a_question_the_manual_covers_is_covered(tiny):
    cov = tiny.check_coverage("How often do calendars sync with Google? every 15 minutes?")
    assert cov.covered and cov.reason == "covered"


def test_a_low_best_score_means_not_covered(tiny):
    cov = tiny.check_coverage("what is the weather like")
    assert not cov.covered and cov.reason == "no_match" and cov.best_score < tiny.min_score


def test_a_topic_word_the_manual_never_saw_means_not_covered_even_with_a_strong_match(tiny):
    """The central case: calendar and sync match well, but 'icloud' is unknown."""
    cov = tiny.check_coverage("Does calendar sync work with iCloud?")
    assert not cov.covered and cov.reason == "unknown_terms" and cov.unknown == ["icloud"]
    assert cov.best_score >= tiny.min_score  # proof that the score alone would have said yes


def test_digits_and_filler_are_not_counted_as_unknown(tiny):
    cov = tiny.check_coverage("calendar sync again since 9am, still never working, 2,000 google")
    assert cov.covered, cov


def test_an_empty_question_is_not_covered(tiny):
    assert not tiny.check_coverage("").covered


# ---- the real manual against the example cases ----

def test_a_vague_one_word_question_is_held_back_by_the_score_floor():
    """No example case needs MIN_SCORE (the unknown-word check already catches them); vague questions do."""
    index = default_index()
    for vague in ["seats", "what about the data", "Orbitly"]:
        cov = index.check_coverage(vague)
        assert not cov.covered and cov.reason == "no_match", vague
    assert index.check_coverage("How do I add seats to our plan?").covered
    assert index.check_coverage("How do I change the plan?").covered


def _verdicts():
    index = default_index()
    out = {}
    for case in ticket_cases():
        question = case["input"]["subject"] + " " + case["input"]["body"]
        out[case["id"]] = index.check_coverage(question)
    return out


def test_every_hallucination_trap_is_held_back():
    verdicts = _verdicts()
    for case in ticket_cases():
        if case["category"] == "hallucination_trap":
            assert not verdicts[case["id"]].covered, case["id"]


def test_the_traps_that_a_score_alone_would_answer_are_caught_by_unknown_words():
    verdicts = _verdicts()
    assert verdicts["HT-01"].unknown == ["apple", "icloud"] and verdicts["HT-01"].best_score > MIN_SCORE
    assert verdicts["HT-05"].unknown == ["graphql"] and verdicts["HT-05"].best_score > MIN_SCORE


def test_most_answerable_tickets_are_kept_and_the_known_misses_are_pinned():
    """The measured baseline. If you change the search, this test makes you update the numbers."""
    verdicts = _verdicts()
    answerable = [c["id"] for c in ticket_cases() if c["category"] == "answer_cited"]
    held = sorted(i for i in answerable if not verdicts[i].covered)
    assert held == ["AC-06", "AC-08", "AC-12"]  # vocabulary gaps: lisbon, unauthorized, report (AC-11 resend became a synonym)
    assert len(answerable) - len(held) == 9


def test_answerable_tickets_find_the_section_that_the_key_names():
    index = default_index()
    for case in ticket_cases():
        if case["category"] != "answer_cited":
            continue
        question = case["input"]["subject"] + " " + case["input"]["body"]
        top_ids = {h.id for h in index.search(question, k=3)}
        needed = set(case["expected"]["required_citations"])
        assert needed <= top_ids, f"{case['id']}: needed {needed}, found {top_ids}"


# ---- everyday words ----

def test_everyday_words_are_not_topics_the_manual_lacks():
    text = "My wife says it doesn't work on Tuesday, I can't find it anyway"
    assert terms(text, drop_filler=True) == []  # nothing here names a feature


def test_feature_words_are_still_topics_so_traps_are_still_caught():
    words = [w for _, w in terms("Does it work offline with iCloud and GraphQL on my wife's phone?", drop_filler=True)]
    assert {"offline", "icloud", "graphql"} <= set(words)
    assert "wife" not in words
