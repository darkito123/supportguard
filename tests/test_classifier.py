"""Tests for the keyword classifier. The example sentences are invented for these tests;
they are not copied from evals/cases.jsonl."""
import pytest

from app.classifier import CATEGORY_KEYWORDS, CATEGORY_ORDER, classify


@pytest.mark.parametrize(
    "subject, body, category, component",
    [
        ("Outlook problem", "My Outlook events are not syncing any more.", "calendar_sync", "calendar-sync"),
        ("Locked out", "I forgot my password and cannot sign in.", "login", None),
        ("Invoice", "Where do I find last month's invoice?", "billing", None),
        ("Rate limits", "We keep getting 429 from the API.", "api", "api"),
        ("Webhook deliveries", "Deliveries fail and Orbitly does not retry.", "webhooks", "webhooks"),
        ("Need a CSV", "Please tell me how to export our schedules.", "export", None),
        ("Clock change", "After daylight saving the shifts are an hour off.", "time_zone", None),
        ("Dashboard", "The page shows a spinner and won't load.", "app_down", "web-app"),
        ("Editing", "A new member can't edit any schedule.", "permissions", None),
    ],
)
def test_each_category_is_recognised(subject, body, category, component):
    result = classify(subject, body)
    assert result.category == category
    assert result.component == component


def test_unrelated_text_gives_none_not_a_label():
    result = classify("Hello", "Nice weather today, just saying thanks.")
    assert (result.category, result.component, result.score, result.matched) == (None, None, 0, [])


def test_whole_words_only():
    assert classify("Geography", "The capital of France is Paris.").category is None
    assert classify("Travel", "I am visiting Seattle next week.").category is None
    # a keyword hidden at the END of a longer word must not match either ("rest" in "forest")
    assert classify("Walk", "We walked through the forest.").category is None


def test_plural_and_ing_endings_are_allowed():
    assert classify("x", "Everything keeps syncing and then it synced twice.").category == "calendar_sync"
    assert classify("x", "We need more seats.").category == "billing"


def test_curly_apostrophe_is_treated_like_a_normal_one():
    assert classify("x", "She can’t edit the rota.").category == "permissions"


def test_subject_counts_more_than_body():
    # subject: 1 billing keyword (2 points). body: 1 calendar keyword (1 point).
    result = classify("Invoice", "My calendar looks fine otherwise.")
    assert result.category == "billing"
    assert result.score == 2


def test_matched_keywords_are_reported_for_the_winner():
    result = classify("Webhook retries", "Nothing arrives.")
    assert result.category == "webhooks"
    assert result.matched == ["webhook", "retries"]


def test_a_tie_goes_to_the_category_listed_first():
    # one body keyword each: "invoice" (billing) and "csv" (export)
    result = classify("x", "The invoice and the csv are both odd.")
    tied = {"billing", "export"}
    expected = next(c for c in CATEGORY_ORDER if c in tied)
    assert result.category == expected


def test_every_category_has_keywords_and_keywords_are_lowercase():
    for category, keywords in CATEGORY_KEYWORDS.items():
        assert keywords, category
        assert all(k == k.lower() for k in keywords), category
