"""Which knowledge base and which company SupportGuard is working with.

By default this is the synthetic Orbitly manual in `data/kb/`. To use another knowledge base, point
the environment variable `SUPPORTGUARD_KB_DIR` at a folder made by `scripts/import_kb.py`:

    manual.md       the sections, in the format `app/kb.py` reads
    metadata.json   owner, audience, sensitivity and review data per section
    profile.json    {"brand": "n8n", "decline_topics": "...", "in_scope_words": [...]}   (optional)
    style.json      greeting, closing and style rules          (optional, else data/style.json)

The variable is read once, when SupportGuard starts, so set it before starting the server, the MCP
server or a script. Nothing else changes: the rules, search, drafter, checks and model stage are the
same code for every knowledge base.
"""
import json
import os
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

if CUSTOM and not MANUAL_FILE.exists():
    raise SystemExit(f"SUPPORTGUARD_KB_DIR is set to {KB_DIR}, but {MANUAL_FILE.name} is not there. "
                     "Make the folder with: python scripts/import_kb.py <folder of Markdown files> --out <folder>")
