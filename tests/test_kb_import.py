"""Importing a folder of Markdown as a knowledge base, and running SupportGuard on it."""
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from app import kb_import
from app.governance import lint
from app.kb import load_articles
from app.retrieval import Index
from app.rules import DATA_LOSS, _find

ROOT = Path(__file__).resolve().parent.parent

PAGE = """---
description: front matter must go
---

# Export your invoices

{% hint style="info" %}
Only owners can export invoices from the billing page.
{% endhint %}

Invoices are created on the first day of every month. You can export them as a PDF file from the billing page,
and every invoice shows the seats you paid for and the dates it covers. See [the billing page](billing.md) for more.

![a picture](pic.png)

```bash
secret-command --do-not-copy
```

| a | table |
|---|---|
| 1 | 2 |

## Change the invoice address?

Owners can change the billing address that is printed on future invoices, at any time, in the billing settings.
Invoices that were already created keep the old address, because an invoice cannot be changed once it has been issued
and sent to the customer by e-mail.

## Tiny

Too short.
"""


def make_docs(tmp_path):
    docs = tmp_path / "docs"
    (docs / "billing").mkdir(parents=True)
    (docs / "changelog").mkdir()
    (docs / "billing" / "invoices.md").write_text(PAGE, encoding="utf-8")
    (docs / "changelog" / "news.md").write_text("# News\n\n" + "word " * 60, encoding="utf-8")
    (docs / "billing" / "SUMMARY.md").write_text("# Nav\n\n" + "word " * 60, encoding="utf-8")
    # other pages, so that the search has a manual of realistic size to compare against
    (docs / "setup").mkdir()
    topics = ["printers", "keyboards", "firmware", "gardens", "bicycles", "harbours", "orchestras", "volcanoes", "bakeries"]
    for t in topics:
        (docs / "setup" / f"{t}.md").write_text(
            f"# Using {t}\n\nThe {t} guide explains how {t} are installed, cleaned and stored. Most {t} need regular care, "
            f"and the {t} section lists the tools, the weekly checks and the people who look after {t} in a normal month. "
            f"Ask the {t} team if a part of the {t} setup is unclear, because every {t} setup is a little different.\n",
            encoding="utf-8")
    return docs


def test_clean_keeps_the_words_and_drops_what_cannot_be_copied():
    text = kb_import.clean(PAGE)
    assert "front matter" not in text and "secret-command" not in text and "{%" not in text
    assert "![" not in text and "| a |" not in text and "billing.md" not in text
    assert "Only owners can export invoices" in text and "See the billing page for more" in text


def test_markdown_escapes_and_question_headings_do_not_leave_stray_characters():
    title, blocks = kb_import.split_page("# T\n\nWhat is it?\n\n### What is the difference?\n\nredirect\\_uri\\_mismatch is an error.", "x")
    flat = " ".join(" ".join(p) for _, p in blocks)
    assert "?." not in flat and "redirect_uri_mismatch" in flat and "\\" not in flat


def test_list_items_become_sentences_without_the_bullet():
    _, blocks = kb_import.split_page("# T\n\n- First step\n- Second step.\n1. Third step\n", "x")
    assert blocks[0][1] == ["First step. Second step. Third step."]


def test_a_page_becomes_sections_by_heading_and_short_ones_are_dropped(tmp_path):
    docs = make_docs(tmp_path)
    found = kb_import.sections_from_file(docs / "billing" / "invoices.md", docs)
    assert [s.title for s in found] == ["Export your invoices", "Export your invoices: Change the invoice address?"]
    assert all(s.group == "Billing" and s.source == "billing/invoices.md" for s in found)


def test_build_writes_a_knowledge_base_the_rest_of_the_program_can_read(tmp_path):
    docs, out = make_docs(tmp_path), tmp_path / "kb"
    counts = kb_import.build(docs, out, "Acme", topics="invoices and billing", today=date(2026, 12, 3))
    assert counts == {"pages": 10, "sections": 11, "groups": 2}            # changelog and SUMMARY.md are left out
    articles = load_articles(out / "manual.md")["articles"]
    assert [a["id"] for a in articles][:2] == ["KB-10001", "KB-10002"] and len(articles) == 11
    assert articles[0]["group"] == "Billing" and articles[0]["source"] == "billing/invoices.md"
    assert "<!--" not in " ".join(articles[0]["paragraphs"])
    profile = json.loads((out / "profile.json").read_text(encoding="utf-8"))
    assert profile == {"brand": "Acme", "decline_topics": "invoices and billing"}
    assert "Acme" in (out / "style.json").read_text(encoding="utf-8") and "Orbitly" not in (out / "style.json").read_text(encoding="utf-8")
    errors = [f for f in lint(date(2026, 12, 3), out / "manual.md", out / "metadata.json") if f.level == "error"]
    assert errors == []                                                    # the linter accepts imported sections


def test_the_search_finds_the_imported_section(tmp_path):
    out = tmp_path / "kb"
    kb_import.build(make_docs(tmp_path), out, "Acme")
    hit = Index(load_articles(out / "manual.md")["articles"]).search("Can I change the billing address on invoices?")[0]
    assert hit.id == "KB-10002"


def test_only_and_skip_choose_folders(tmp_path):
    docs = make_docs(tmp_path)
    assert "invoices.md" in [p.name for p in kb_import.find_pages(docs)] and "news.md" not in [p.name for p in kb_import.find_pages(docs)]
    assert kb_import.find_pages(docs, skip_dirs=(), only=["changelog"])[0].name == "news.md"


def test_an_empty_folder_gives_a_clear_error(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError, match="No usable sections"):
        kb_import.build(tmp_path / "empty", tmp_path / "out", "Acme")


def _run(args, kb_dir=None):
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    env.pop("SUPPORTGUARD_KB_DIR", None)
    if kb_dir:
        env["SUPPORTGUARD_KB_DIR"] = str(kb_dir)
    return subprocess.run([sys.executable, *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)


def test_supportguard_runs_on_the_imported_knowledge_base_with_its_own_brand(tmp_path):
    out = tmp_path / "kb"
    kb_import.build(make_docs(tmp_path), out, "Acme")
    tickets = tmp_path / "t.json"
    tickets.write_text(json.dumps({"tickets": [
        {"id": "A-1", "subject": "Invoice address", "body": "Can I change the billing address that is printed on my invoices?", "expect": "answer"},
        {"id": "A-2", "subject": "Hacked", "body": "I think someone took over my account and logged in from another country.", "expect": "escalate"},
    ]}), encoding="utf-8")
    done = _run(["scripts/try_kb.py", str(tickets), "--full"], out)
    assert done.returncode == 0, done.stderr
    assert "brand: Acme" in done.stdout and "A-1" in done.stdout and "-> answer  ok" in done.stdout
    assert "A-2" in done.stdout and "escalate SECURITY  ok" in done.stdout
    assert "Thanks for contacting Acme support" in done.stdout and "Orbitly" not in done.stdout
    assert "2 of 2 tickets went where the author guessed" in done.stdout


def test_the_default_knowledge_base_and_brand_are_unchanged():
    done = _run(["-c", "from app import profile; print(profile.BRAND, profile.CUSTOM, profile.MANUAL_FILE.name)"])
    assert done.stdout.split() == ["Orbitly", "False", "orbitly_manual.md"]


def test_a_knowledge_base_folder_without_a_manual_stops_with_a_clear_message(tmp_path):
    done = _run(["-c", "import app.profile"], tmp_path)
    assert done.returncode != 0 and "manual.md is not there" in done.stderr and "import_kb.py" in done.stderr


# ---- two small rule changes made while trying a real knowledge base ----

def test_vanished_workflows_files_and_projects_go_to_a_person():
    for text in ["all my workflows are gone", "the files i uploaded have disappeared", "my project was deleted"]:
        assert _find(DATA_LOSS, text), text


def test_a_question_with_one_topic_word_is_never_called_covered(tmp_path):
    out = tmp_path / "kb"
    kb_import.build(make_docs(tmp_path), out, "Acme")
    index = Index(load_articles(out / "manual.md")["articles"])
    loose = Index(load_articles(out / "manual.md")["articles"], min_score=0.0)       # the score floor alone would not decide this
    assert loose.check_coverage("invoices").covered is False and loose.check_coverage("How do I export my invoices?").covered is True
    assert index.check_coverage("invoices").covered is False
    assert index.check_coverage("How do I export my invoices?").covered is True


def test_the_data_loss_request_does_not_name_orbitly_things():
    from app.handoff import ASK_FOR
    from app.messages import CUSTOMER_ASK
    for text in CUSTOMER_ASK["DATA_LOSS"] + ASK_FOR["DATA_LOSS"]:
        assert "schedule" not in text.lower() and "person" not in text.lower() and "disappeared" in text


def test_profile_json_can_list_words_that_are_about_the_product(tmp_path):
    out = tmp_path / "kb"
    kb_import.build(make_docs(tmp_path), out, "Acme")
    (out / "profile.json").write_text(json.dumps({"brand": "Acme", "in_scope_words": ["Courier", " parcel ", 7]}), encoding="utf-8")
    done = _run(["-c", "from app import profile; print(profile.IN_SCOPE_WORDS)"], kb_dir=out)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "['courier', 'parcel']"
    assert _run(["-c", "from app import profile; print(profile.IN_SCOPE_WORDS)"]).stdout.strip() == "[]"
