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

ROOT = Path(__file__).resolve().parent.parent
MANUAL_FILE = ROOT / "data" / "kb" / "orbitly_manual.md"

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
        articles.append({
            "id": kb_id,
            "title": match.group(2),
            "group": GROUPS.get(kb_id[3], "Other"),
            "paragraphs": _paragraphs(text[match.end():end]),
        })
    return {"intro": intro, "articles": articles}


def titles(path: Path = MANUAL_FILE) -> Dict[str, str]:
    """{"KB-204": "Calendar sync frequency and supported providers", ...}"""
    return {a["id"]: a["title"] for a in load_articles(path)["articles"]}


def _paragraphs(block: str) -> List[str]:
    """Split on blank lines and join each paragraph's lines into one string."""
    parts = re.split(r"\n\s*\n", block.strip())
    return [" ".join(line.strip() for line in part.splitlines()) for part in parts if part.strip()]
