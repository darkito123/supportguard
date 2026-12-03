"""Knowledge governance: checks that the manual follows the standard in docs/knowledge_standard.md.

SupportGuard can only be as good as the knowledge it reads. This module treats the manual like a
small content program: every section has an owner, an audience, a sensitivity level and a review
date, and a linter reports what breaks the standard (missing data, overdue reviews, hard-to-read
sentences, vague phrases, near-duplicate content).

It reads `data/kb/metadata.json` next to the manual and changes nothing. Errors fail the check;
warnings are advice.
"""
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

from app.kb import GROUPS, load_articles
from app.profile import MANUAL_FILE, METADATA_FILE as _METADATA

METADATA_FILE = _METADATA

REQUIRED_FIELDS = ["owner", "audience", "sensitivity", "last_reviewed", "review_every_days", "source_of_truth"]
AUDIENCES = {"customer", "internal"}
SENSITIVITY = {"public", "internal", "restricted"}
MAX_TITLE_CHARS = 70
MAX_SENTENCE_WORDS = 40
DUPLICATE_OVERLAP = 0.8          # share of shared words between two sentences
VAGUE = ["click here", "tbd", "todo", "etc.", "and so on", "as discussed", "see above"]


@dataclass
class Finding:
    level: str      # "error" or "warning"
    section: str    # KB-xxx, or "-" for the whole manual
    check: str
    message: str


def load_metadata(path: Path = METADATA_FILE) -> Dict[str, Dict]:
    return json.loads(path.read_text(encoding="utf-8"))["sections"]


def _sentences(paragraphs: List[str]) -> List[str]:
    out: List[str] = []
    for p in paragraphs:
        out += [s.strip() for s in re.split(r"(?<=[.!?])\s+", p) if s.strip()]
    return out


def _words(sentence: str) -> frozenset:
    return frozenset(re.findall(r"[a-z0-9]+", sentence.lower()))


def lint(today: Optional[date] = None, manual: Path = MANUAL_FILE, metadata: Path = METADATA_FILE) -> List[Finding]:
    today = today or date.today()
    articles = load_articles(manual)["articles"]
    meta = load_metadata(metadata)
    found: List[Finding] = []

    ids = {a["id"] for a in articles}
    for orphan in sorted(set(meta) - ids):
        found.append(Finding("error", orphan, "orphan-metadata", "Metadata exists but the manual has no such section."))

    seen_titles: Dict[str, str] = {}
    for a in articles:
        sid = a["id"]
        if a.get("source") is None and sid[3] not in GROUPS:   # imported sections carry their own group
            found.append(Finding("error", sid, "id-scheme", f"The first digit of the ID must be one of {sorted(GROUPS)}."))
        if len(a["title"]) > MAX_TITLE_CHARS:
            found.append(Finding("warning", sid, "title-length", f"Title is {len(a['title'])} characters; keep it under {MAX_TITLE_CHARS}."))
        if a["title"].lower() in seen_titles:
            found.append(Finding("error", sid, "duplicate-title", f"Same title as {seen_titles[a['title'].lower()]}."))
        seen_titles[a["title"].lower()] = sid

        m = meta.get(sid)
        if m is None:
            found.append(Finding("error", sid, "missing-metadata", "No owner, audience, sensitivity or review date."))
        else:
            for f in REQUIRED_FIELDS:
                if not m.get(f):
                    found.append(Finding("error", sid, "missing-field", f"Field '{f}' is empty."))
            if m.get("audience") and m["audience"] not in AUDIENCES:
                found.append(Finding("error", sid, "bad-value", f"audience must be one of {sorted(AUDIENCES)}."))
            if m.get("sensitivity") and m["sensitivity"] not in SENSITIVITY:
                found.append(Finding("error", sid, "bad-value", f"sensitivity must be one of {sorted(SENSITIVITY)}."))
            if m.get("audience") == "customer" and m.get("sensitivity") not in (None, "public"):
                found.append(Finding("error", sid, "access", "A section for customers must have sensitivity 'public'."))
            try:
                age = (today - date.fromisoformat(m["last_reviewed"])).days
                if age > int(m["review_every_days"]):
                    found.append(Finding("error", sid, "overdue-review",
                                         f"Last reviewed {age} days ago; the limit is {m['review_every_days']}. Owner: {m.get('owner')}."))
            except (KeyError, ValueError, TypeError):
                found.append(Finding("error", sid, "bad-value", "last_reviewed must be a date (YYYY-MM-DD) and review_every_days a number."))

        text = " ".join(a["paragraphs"]).lower()
        for phrase in VAGUE:
            if phrase in text:
                found.append(Finding("warning", sid, "vague-phrase", f"Contains '{phrase}'. Say exactly what or where."))
        for s in _sentences(a["paragraphs"]):
            n = len(s.split())
            if n > MAX_SENTENCE_WORDS:
                found.append(Finding("warning", sid, "long-sentence", f"A sentence has {n} words: \"{s[:50]}...\""))

    # Near-duplicate sentences across different sections: content sprawl.
    pool = [(a["id"], s, _words(s)) for a in articles for s in _sentences(a["paragraphs"]) if len(s.split()) >= 6]
    for i, (id_a, s_a, w_a) in enumerate(pool):
        for id_b, s_b, w_b in pool[i + 1:]:
            if id_a != id_b and len(w_a & w_b) / max(1, min(len(w_a), len(w_b))) >= DUPLICATE_OVERLAP:
                found.append(Finding("warning", id_a, "near-duplicate", f"Very similar sentence in {id_b}: \"{s_a[:50]}...\""))
    return found


def summary(findings: List[Finding]) -> str:
    errors = sum(f.level == "error" for f in findings)
    warnings = len(findings) - errors
    return f"{errors} error(s), {warnings} warning(s)"
