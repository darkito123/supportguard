"""Turn a folder of Markdown files into a knowledge base SupportGuard can use.

    python scripts/import_kb.py <folder of .md files> --out kb_sources/mykb --name "MyProduct"

The result is a folder with `manual.md`, `metadata.json`, `profile.json` and `style.json`
(see `app/profile.py`). Nothing is sent anywhere and the source folder is only read.

What it does to each page, in plain words:
  * drops what a sentence cannot be copied from: front matter, code blocks, tables, images, HTML,
    GitBook tags such as `{% hint %}`, and the link addresses (the link text stays);
  * makes one section per page, or one per `##` heading when the page has them;
  * keeps sections of at least MIN_WORDS words and cuts a section at MAX_WORDS;
  * gives every section a stable ID (`KB-10001`, `KB-10002`, ...), its source file and a group
    (the first folder name), so every reply can be traced back to the page it came from.

It does not judge the content. Owner, audience and review dates are placeholders (owner = the group,
audience = customer, review every 365 days): a real owner replaces them. Importing is a way to try
SupportGuard on a real knowledge base, not a review of that knowledge base.
"""
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

MIN_WORDS = 40
MAX_WORDS = 450
MAX_TITLE = 70
FIRST_ID = 10001
DEFAULT_SKIP_DIRS = ("changelog", "reusable-content", "contribute", "_workflows")
SKIP_FILES = ("SUMMARY.md",)

_FRONT = re.compile(r"\A---\s*\n.*?\n---\s*\n", re.S)
_FENCE = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.S | re.M)
_GB_TAG = re.compile(r"^\s*\{%.*?%\}\s*$", re.M)
_GB_INLINE = re.compile(r"\{%.*?%\}")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_HTML = re.compile(r"</?[A-Za-z][^>]*>")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_AUTOLINK = re.compile(r"<(https?://[^>]+)>")
_EMPHASIS = re.compile(r"(\*\*|__|\*|`)")
_LIST = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_SENTENCE_END = re.compile(r"[.!?:]$")
_ESCAPED = re.compile(r"\\([\\`*_{}\[\]()#+.!|<>~-])")


@dataclass
class Section:
    title: str
    words: List[str]
    paragraphs: List[str]
    source: str
    group: str


def clean(text: str) -> str:
    """Markdown with the parts removed that a sentence cannot be copied from."""
    text = _FRONT.sub("", text)
    text = _FENCE.sub("", text)
    text = _COMMENT.sub("", text)
    text = _GB_TAG.sub("", text)
    text = _GB_INLINE.sub("", text)
    text = _IMAGE.sub("", text)
    text = _LINK.sub(r"\1", text)
    text = _AUTOLINK.sub(r"\1", text)
    text = _HTML.sub("", text)
    text = _ESCAPED.sub(r"\1", text)
    text = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("|"))
    return text


def _plain(line: str) -> str:
    return re.sub(r"\s+", " ", _EMPHASIS.sub("", line)).strip()


def split_page(text: str, fallback_title: str) -> Tuple[str, List[Tuple[str, List[str]]]]:
    """(page title, [(section heading or "", paragraphs)]). `##` starts a new section, deeper headings stay inside."""
    title = fallback_title
    sections: List[Tuple[str, List[List[str]]]] = [("", [[]])]
    for raw in clean(text).splitlines():
        m = _HEADING.match(raw.strip())
        if m:
            level, heading = len(m.group(1)), _plain(m.group(2))
            if level == 1:
                title = heading or title
            elif level == 2:
                sections.append((heading, [[]]))
            elif heading:
                sections[-1][1].append([heading if _SENTENCE_END.search(heading) else heading + "."])
                sections[-1][1].append([])
            continue
        line = raw.strip()
        if not line:
            if sections[-1][1][-1]:
                sections[-1][1].append([])
            continue
        line = _plain(_LIST.sub("", line))
        if not line:
            continue
        if _LIST.match(raw) and not _SENTENCE_END.search(line):
            line += "."
        sections[-1][1][-1].append(line)
    out = []
    for heading, blocks in sections:
        paragraphs = [" ".join(b) for b in blocks if b]
        out.append((heading, paragraphs))
    return title, out


def _shorten(title: str) -> str:
    if len(title) <= MAX_TITLE:
        return title
    cut = title[: MAX_TITLE - 1].rsplit(" ", 1)[0]
    return cut.rstrip(" :,-") + "…"


def sections_from_file(path: Path, root: Path) -> List[Section]:
    rel = path.relative_to(root).as_posix()
    parts = rel.split("/")
    group = parts[0].replace("-", " ").replace("_", " ").title() if len(parts) > 1 else "General"
    fallback = path.stem.replace("-", " ").replace("_", " ").capitalize()
    if path.stem.lower() == "readme" and len(parts) > 1:
        fallback = parts[-2].replace("-", " ").replace("_", " ").capitalize()
    page_title, blocks = split_page(path.read_text(encoding="utf-8", errors="replace"), fallback)
    out: List[Section] = []
    for heading, paragraphs in blocks:
        words, kept, count = [], [], 0
        for p in paragraphs:
            n = len(p.split())
            if count and count + n > MAX_WORDS:
                break
            kept.append(p)
            count += n
        if count < MIN_WORDS:
            continue
        title = page_title if not heading else f"{page_title}: {heading}"
        out.append(Section(_shorten(title), words, kept, rel, group))
    return out


def find_pages(folder: Path, skip_dirs: Iterable[str] = DEFAULT_SKIP_DIRS, only: Optional[Iterable[str]] = None) -> List[Path]:
    skip, wanted = set(skip_dirs), set(only or [])
    pages = []
    for path in sorted(folder.rglob("*.md")):
        rel = path.relative_to(folder)
        if path.name in SKIP_FILES or any(part in skip or part.startswith(".") for part in rel.parts[:-1]):
            continue
        if wanted and rel.parts[0] not in wanted:
            continue
        pages.append(path)
    return pages


def build(folder: Path, out: Path, brand: str, topics: Optional[str] = None, skip_dirs: Iterable[str] = DEFAULT_SKIP_DIRS,
          only: Optional[Iterable[str]] = None, max_sections: Optional[int] = None, today: Optional[date] = None,
          style_source: Optional[Path] = None) -> Dict[str, int]:
    """Write manual.md, metadata.json, profile.json and style.json into `out`. Returns counts."""
    today = today or date.today()
    pages = find_pages(folder, skip_dirs, only)
    sections: List[Section] = []
    for page in pages:
        sections += sections_from_file(page, folder)
    sections = _unique_titles(sections)
    if max_sections:
        sections = sections[:max_sections]
    if not sections:
        raise ValueError(f"No usable sections found in {folder}. Is it a folder of Markdown (.md) files?")

    lines = [f"# {brand} knowledge base", "",
             f"Imported from `{folder.name}` by scripts/import_kb.py. One section per page or heading; "
             "code, tables, images and link addresses were removed.", ""]
    meta: Dict[str, Dict[str, object]] = {}
    for i, s in enumerate(sections):
        sid = f"KB-{FIRST_ID + i}"
        lines += [f"## {sid} — {s.title}", f"<!-- group: {s.group} | source: {s.source} -->", ""]
        for p in s.paragraphs:
            lines += [p, ""]
        meta[sid] = {"owner": f"{s.group} (placeholder)", "audience": "customer", "sensitivity": "public",
                     "last_reviewed": today.isoformat(), "review_every_days": 365, "source_of_truth": s.source}
    out.mkdir(parents=True, exist_ok=True)
    (out / "manual.md").write_text("\n".join(lines), encoding="utf-8")
    (out / "metadata.json").write_text(json.dumps(
        {"_about": f"Placeholder governance data written by scripts/import_kb.py on {today.isoformat()}. "
                   "A real owner and review date per section replace it.", "sections": meta}, indent=2, ensure_ascii=False), encoding="utf-8")
    profile = {"brand": brand}
    if topics:
        profile["decline_topics"] = topics
    (out / "profile.json").write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")
    base = style_source or Path(__file__).resolve().parent.parent / "data" / "style.json"
    (out / "style.json").write_text(base.read_text(encoding="utf-8").replace("Orbitly", brand), encoding="utf-8")
    return {"pages": len(pages), "sections": len(sections), "groups": len({s.group for s in sections})}


def _unique_titles(sections: List[Section]) -> List[Section]:
    seen: Dict[str, int] = {}
    for s in sections:
        key = s.title.lower()
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > 1:
            parent = s.source.split("/")[-2] if "/" in s.source else s.group
            s.title = _shorten(f"{s.title} ({parent.replace('-', ' ')})")
            key = s.title.lower()
            if seen.get(key, 0) and key != s.title.lower():
                pass
            seen[key] = seen.get(key, 0) + 1
            if seen[key] > 1:
                s.title = _shorten(f"{s.title} {seen[key]}")
    return sections
