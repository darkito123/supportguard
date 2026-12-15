"""Which knowledge base and which company SupportGuard is working with.

By default this is the synthetic Orbitly manual in `data/kb/`. To use another knowledge base, point
the environment variable `SUPPORTGUARD_KB_DIR` at a folder made by `scripts/import_kb.py`:

    manual.md       the sections, in the format `app/kb.py` reads
    metadata.json   owner, audience, sensitivity and review data per section
    profile.json    {"brand": "n8n", "decline_topics": "...", "in_scope_words": [...], "ask_overrides": {...}}   (optional)
    style.json      greeting, closing and style rules          (optional, else data/style.json)
    synonyms.json   {"groups": [["sync", "refresh"], ...]}  words that mean the same (optional, added to data/synonyms.json)

The variable is read once, when SupportGuard starts, so set it before starting the server, the MCP
server or a script. Nothing else changes: the rules, search, drafter, checks and model stage are the
same code for every knowledge base.
"""
import json
import os
import re
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DIR = ROOT / "data" / "kb"
DEFAULT_BRAND = "Orbitly"
DEFAULT_DECLINE_TOPICS = "schedules, calendar sync, plans and the API"

_env = os.environ.get("SUPPORTGUARD_KB_DIR", "").strip()
CUSTOM = bool(_env)
KB_DIR = Path(_env).expanduser().resolve() if CUSTOM else DEFAULT_DIR

MANUAL_FILE = KB_DIR / "manual.md" if CUSTOM else DEFAULT_DIR / "orbitly_manual.md"
METADATA_FILE = KB_DIR / "metadata.json"
STYLE_FILE = (KB_DIR / "style.json") if (CUSTOM and (KB_DIR / "style.json").exists()) else ROOT / "data" / "style.json"


def _load_profile() -> Dict[str, Any]:
    path = KB_DIR / "profile.json"
    if CUSTOM and path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


_PROFILE = _load_profile()
BRAND: str = _PROFILE.get("brand") or DEFAULT_BRAND
DECLINE_TOPICS: str = _PROFILE.get("decline_topics") or DEFAULT_DECLINE_TOPICS
# Words that mean a ticket is about this product, even if a general off-topic rule would refuse it. A scheduling
# desk for people who get deliveries ("courier", "parcel") must not decline a ticket about a delivery window.
IN_SCOPE_WORDS = [w.strip().lower() for w in _PROFILE.get("in_scope_words", []) if isinstance(w, str) and w.strip()]

# Wording of what a vague ticket is asked for, per reason code, when a product has no screenshots or timestamps to ask
# for. Example in profile.json: "ask_overrides": {"LOW_CONFIDENCE": ["first request", "second request"]}.
# It replaces the built-in list for that reason, in the customer message and in the agent's brief.
ASK_OVERRIDES: Dict[str, list] = {
    str(code): [str(item) for item in items if str(item).strip()]
    for code, items in (_PROFILE.get("ask_overrides") or {}).items()
    if isinstance(items, list)
}



def parse_synonym_groups(data: Any) -> list:
    """[["sync", "refresh", ...], ...] from the parsed JSON of a synonyms file ({"groups": [...]}).

    Only single words count (the search works on words); anything else is skipped, so a typo in the file
    cannot stop SupportGuard from starting."""
    groups = []
    for group in (data.get("groups") if isinstance(data, dict) else None) or []:
        if not isinstance(group, list):
            continue
        words = []
        for item in group:
            word = str(item).strip().lower()
            if re.fullmatch(r"[a-z0-9]+", word) and word not in words:
                words.append(word)
        if len(words) >= 2:
            groups.append(words)
    return groups


def _load_synonym_groups() -> list:
    """The built-in groups (data/synonyms.json) plus the knowledge base's own (SUPPORTGUARD_KB_DIR/synonyms.json)."""
    groups: list = []
    paths = [ROOT / "data" / "synonyms.json"] + ([KB_DIR / "synonyms.json"] if CUSTOM else [])
    for path in paths:
        if path.exists():
            try:
                groups += parse_synonym_groups(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
    return groups


SYNONYM_GROUPS: list = _load_synonym_groups()

if CUSTOM and not MANUAL_FILE.exists():
    raise SystemExit(f"SUPPORTGUARD_KB_DIR is set to {KB_DIR}, but {MANUAL_FILE.name} is not there. "
                     "Make the folder with: python scripts/import_kb.py <folder of Markdown files> --out <folder>")
