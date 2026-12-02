"""The knowledge linter: each check fires on a small broken manual, and the real manual is clean."""
import json
from datetime import date

import pytest

from app.governance import lint, load_metadata, METADATA_FILE
from app.kb import load_articles

GOOD_META = {"owner": "Scheduling", "audience": "customer", "sensitivity": "public",
             "last_reviewed": "2026-11-15", "review_every_days": 90, "source_of_truth": "the product"}
TODAY = date(2026, 12, 2)


def make(tmp_path, manual, meta):
    m = tmp_path / "manual.md"
    m.write_text(manual, encoding="utf-8")
    md = tmp_path / "metadata.json"
    md.write_text(json.dumps({"sections": meta}), encoding="utf-8")
    return lint(TODAY, m, md)


def checks(findings):
    return {(f.section, f.check) for f in findings}


MANUAL = "# Manual\n\n## KB-201 — Sharing a schedule\n\nOwners can share a schedule with any member of the team.\n"


def test_clean_manual_has_no_findings(tmp_path):
    assert make(tmp_path, MANUAL, {"KB-201": GOOD_META}) == []


def test_real_manual_is_clean_today():
    assert lint(TODAY) == []


def test_every_real_section_has_metadata_and_nothing_extra():
    ids = {a["id"] for a in load_articles()["articles"]}
    assert set(load_metadata(METADATA_FILE)) == ids


def test_missing_metadata_and_orphan(tmp_path):
    found = checks(make(tmp_path, MANUAL, {"KB-999": GOOD_META}))
    assert ("KB-201", "missing-metadata") in found and ("KB-999", "orphan-metadata") in found


@pytest.mark.parametrize("field", ["owner", "audience", "sensitivity", "last_reviewed", "review_every_days", "source_of_truth"])
def test_each_required_field(tmp_path, field):
    meta = dict(GOOD_META, **{field: ""})
    assert ("KB-201", "missing-field") in checks(make(tmp_path, MANUAL, {"KB-201": meta}))


def test_overdue_review_names_the_owner(tmp_path):
    meta = dict(GOOD_META, last_reviewed="2026-01-01")
    found = make(tmp_path, MANUAL, {"KB-201": meta})
    overdue = [f for f in found if f.check == "overdue-review"]
    assert overdue and "Scheduling" in overdue[0].message and overdue[0].level == "error"


def test_review_exactly_on_the_limit_is_fine(tmp_path):
    meta = dict(GOOD_META, last_reviewed="2026-09-03", review_every_days=90)  # exactly 90 days
    assert make(tmp_path, MANUAL, {"KB-201": meta}) == []


def test_customer_section_cannot_be_restricted(tmp_path):
    meta = dict(GOOD_META, sensitivity="restricted")
    assert ("KB-201", "access") in checks(make(tmp_path, MANUAL, {"KB-201": meta}))


def test_bad_values(tmp_path):
    assert ("KB-201", "bad-value") in checks(make(tmp_path, MANUAL, {"KB-201": dict(GOOD_META, audience="everyone")}))
    assert ("KB-201", "bad-value") in checks(make(tmp_path, MANUAL, {"KB-201": dict(GOOD_META, last_reviewed="yesterday")}))


def test_vague_phrase_and_long_sentence_are_warnings(tmp_path):
    long = " ".join(["word"] * 45) + "."
    manual = f"# M\n\n## KB-201 — Sharing\n\nSee below, click here for details. {long}\n"
    found = make(tmp_path, manual, {"KB-201": GOOD_META})
    assert {f.level for f in found} == {"warning"}
    assert {"vague-phrase", "long-sentence"} <= {f.check for f in found}


def test_duplicate_title_and_bad_id_digit(tmp_path):
    manual = "# M\n\n## KB-201 — Same\n\nOne.\n\n## KB-202 — Same\n\nTwo.\n\n## KB-901 — Other\n\nThree.\n"
    meta = {k: GOOD_META for k in ("KB-201", "KB-202", "KB-901")}
    found = checks(make(tmp_path, manual, meta))
    assert ("KB-202", "duplicate-title") in found and ("KB-901", "id-scheme") in found


def test_near_duplicate_sentences_across_sections(tmp_path):
    s = "Owners and admins can invite new members from the members page."
    manual = f"# M\n\n## KB-101 — A\n\n{s}\n\n## KB-102 — B\n\n{s}\n"
    found = make(tmp_path, manual, {"KB-101": GOOD_META, "KB-102": GOOD_META})
    assert any(f.check == "near-duplicate" for f in found)


def test_same_sentence_twice_in_one_section_is_not_flagged(tmp_path):
    s = "Owners and admins can invite new members from the members page."
    manual = f"# M\n\n## KB-101 — A\n\n{s} {s}\n"
    assert not any(f.check == "near-duplicate" for f in make(tmp_path, manual, {"KB-101": GOOD_META}))


def test_contributor_guide_matches_the_linter():
    """The guide must name every field the linter requires, and the commands it tells people to run must exist."""
    from pathlib import Path
    from app.governance import REQUIRED_FIELDS, MAX_SENTENCE_WORDS, MAX_TITLE_CHARS
    root = Path(__file__).resolve().parent.parent
    guide = (root / "docs" / "contributor_guide.md").read_text(encoding="utf-8")
    template = (root / "docs" / "templates" / "section_template.md").read_text(encoding="utf-8")
    for field in REQUIRED_FIELDS:
        assert f"`{field}`" in guide, field
        assert f'"{field}"' in template, field
    assert f"{MAX_SENTENCE_WORDS} words" in guide and f"under {MAX_TITLE_CHARS} characters" in guide
    assert (root / "scripts" / "lint_kb.py").exists() and "scripts/lint_kb.py" in guide
