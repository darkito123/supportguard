"""Synonyms: a customer says "refresh", the manual says "sync". Word groups make the search and the unknown-words
check understand that, without guessing: only groups somebody wrote down count."""
import json

from app.profile import parse_synonym_groups
from app.retrieval import SYNONYM_WEIGHT, Index, synonym_map

MANUAL = [
    {"id": "KB-1", "title": "Calendar sync", "paragraphs": ["Orbitly does sync your calendar when you open the app."]},
    {"id": "KB-2", "title": "Download your data", "paragraphs": ["You can export everything from the data page."]},
    {"id": "KB-3", "title": "Shifts and rotations", "paragraphs": ["Shifts repeat on a rotation you define."]},
]
GROUPS = [["sync", "refresh", "resync"], ["download", "export"], ["shift", "rota"]]


def index(groups):
    return Index(MANUAL, min_score=1.0, synonyms=groups)


def test_without_groups_a_different_word_is_unknown():
    cover = index([]).check_coverage("my calendar does not refresh")
    assert not cover.covered and cover.unknown == ["refresh"]


def test_with_a_group_the_word_is_known_and_the_section_is_found():
    idx = index(GROUPS)
    hits = idx.search("my calendar does not refresh")
    assert hits[0].id == "KB-1" and "refresh" in hits[0].matched
    assert idx.check_coverage("my calendar does not refresh", hits).covered


def test_a_synonym_counts_less_than_the_exact_word():
    exact = index(GROUPS).search("calendar sync")[0].score
    via = index(GROUPS).search("calendar refresh")[0].score
    assert 0 < via < exact


def test_a_group_does_not_cover_a_topic_it_does_not_name():
    cover = index(GROUPS).check_coverage("does my calendar refresh with iCloud")
    assert not cover.covered and cover.unknown == ["icloud"]


def test_groups_do_not_chain():
    reach = synonym_map([["a1", "b1"], ["b1", "c1"]])
    assert "c1" not in reach["a1"] and reach["b1"] == {"a1", "c1"}


def test_a_word_in_two_groups_reaches_both_groups():
    reach = synonym_map([["schedule", "rota"], ["shift", "rota"]])
    assert reach["rota"] == {"schedul", "shift"}   # stems: "schedule" is stored as "schedul"


def test_the_weight_is_below_one():
    assert 0 < SYNONYM_WEIGHT < 1


def test_the_file_is_read_defensively():
    data = {"groups": [["sync", "refresh"], ["only one"], "nonsense", ["two words", "a b"], ["OK", "Fine", "ok"], [3, "x"]]}
    assert parse_synonym_groups(data) == [["sync", "refresh"], ["ok", "fine"], ["3", "x"]]
    assert parse_synonym_groups(None) == [] and parse_synonym_groups({"groups": "x"}) == []


def test_the_built_in_file_is_valid_json_with_usable_groups():
    from pathlib import Path
    data = json.loads((Path(__file__).resolve().parent.parent / "data" / "synonyms.json").read_text(encoding="utf-8"))
    assert parse_synonym_groups(data) and len(parse_synonym_groups(data)) == len(data["groups"])
