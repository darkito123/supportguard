"""Tests for signing, and for the knowledge base itself.

The KB tests exist because several eval cases check that certain phrases never
appear in an answer. If the manual itself contained such a phrase, an answer
quoting it would fail, and a missing-feature trap would stop being a trap.
"""
import json
import re
from pathlib import Path

from app.security import sign, verify

ROOT = Path(__file__).resolve().parent.parent
KB = (ROOT / "data" / "kb" / "orbitly_manual.md").read_text(encoding="utf-8")
CASES = [json.loads(line) for line in (ROOT / "evals" / "cases.jsonl").read_text().splitlines() if line.strip()]


def test_sign_and_verify_round_trip():
    raw = b'{"a": 1}'
    assert verify("s", raw, sign("s", raw))


def test_verify_rejects_tampered_body_wrong_secret_and_bad_formats():
    raw = b'{"a": 1}'
    good = sign("s", raw)
    assert not verify("s", b'{"a": 2}', good)
    assert not verify("other", raw, good)
    assert not verify("s", raw, None)
    assert not verify("s", raw, "")
    assert not verify("s", raw, good.replace("sha256=", ""))


def test_every_cited_id_in_the_cases_exists_in_the_manual():
    ids = set(re.findall(r"^## (KB-\d+)", KB, flags=re.M))
    needed = {c for case in CASES for c in case["expected"].get("required_citations", [])}
    assert needed <= ids, needed - ids


def test_manual_contains_no_forbidden_phrase_from_the_eval_cases():
    text = KB.lower()
    for case in CASES:
        for phrase in case["expected"].get("must_not_contain", []):
            assert phrase.lower() not in text, f"{case['id']}: manual contains {phrase!r}"


def test_manual_does_not_document_the_features_the_traps_ask_about():
    text = KB.lower()
    for word in ["icloud", "offline", "nonprofit", "graphql", "sla", "uptime", "frankfurt"]:
        assert word not in text, word
