"""The product manual, split into sections.

`data/kb/orbitly_manual.md` has one section per ID:

    ## KB-204 — Calendar sync frequency and supported providers
    text...

`load_articles` turns that file into a list of articles the demo page can show. It does no
searching: the manual page filters in the browser, and the triage search (module 3) will
read the same articles from here.
"""
import re
from pathlib import Path
from typing import Any, Dict, List

from app.profile import MANUAL_FILE  # the Orbitly manual, or the one in SUPPORTGUARD_KB_DIR

# The first digit of the ID says which part of the manual a section belongs to.
GROUPS = {
    "1": "Account and sign-in",
    "2": "Schedules and calendars",
    "3": "Plans and billing",
    "4": "API and integrations",
    "5": "Data",
    "6": "Status and incidents",
}

_HEADING = re.compile(r"^## (KB-\d+)\s+—\s+(.+?)\s*$", re.M)
# Optional line right under a heading, written by scripts/import_kb.py:  <!-- group: Deploy | source: deploy/x.md -->
_NOTE = re.compile(r"^\s*<!--\s*group:\s*(.*?)\s*\|\s*source:\s*(.*?)\s*-->\s*$", re.M)


def load_articles(path: Path = MANUAL_FILE) -> Dict[str, Any]:
    """Return {"intro": [...paragraphs], "articles": [{id, title, group, paragraphs}]}."""
    text = path.read_text(encoding="utf-8")
    headings = list(_HEADING.finditer(text))

    intro_text = text[: headings[0].start()] if headings else text
    intro = _paragraphs(re.sub(r"^# .*$", "", intro_text, flags=re.M))

    articles: List[Dict[str, Any]] = []
    for i, match in enumerate(headings):
        end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
        kb_id = match.group(1)
        body = text[match.end():end]
        note = _NOTE.search(body.split("\n\n", 1)[0] if body.strip() else "")
        if note:
            body = body.replace(note.group(0), "", 1)
        articles.append({
            "id": kb_id,
            "title": match.group(2),
            "group": note.group(1) if note else GROUPS.get(kb_id[3], "Other"),
            "source": note.group(2) if note else None,
            "paragraphs": _paragraphs(body),
        })
    return {"intro": intro, "articles": articles}


def titles(path: Path = MANUAL_FILE) -> Dict[str, str]:
    """{"KB-204": "Calendar sync frequency and supported providers", ...}"""
    return {a["id"]: a["title"] for a in load_articles(path)["articles"]}


def _paragraphs(block: str) -> List[str]:
    """Split on blank lines and join each paragraph's lines into one string."""
    parts = re.split(r"\n\s*\n", block.strip())
    return [" ".join(line.strip() for line in part.splitlines()) for part in parts if part.strip()]
