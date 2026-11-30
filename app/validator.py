"""Check a draft reply before a person sees it. Independent of the drafter.

The checker reads only the draft TEXT and the manual. It does not use anything the drafter
computed, so it can also check a draft written by something else (a later language-model
drafter, or a person). It checks four things:

  1. the draft starts and ends with the standard greeting and closing;
  2. every sentence is followed by a citation like [KB-204];
  3. every cited ID is a real section of the manual;
  4. the sentence really appears in the section it cites.

Honest limit: with the extractive drafter in app/draft.py, checks 2 to 4 cannot fail, because
the drafter copies sentences and cites where it copied them. Here the checker is a safety net
for the day the drafter is replaced, and it is tested with hand-written bad drafts (made-up ID,
wrong section, uncited sentence, invented sentence). Check 4 is an exact-text check: a drafter
that rephrases would need a different check (does the section SUPPORT this claim?).
It also cannot tell whether a correct, cited sentence answers the customer's question.
"""
import re
from dataclasses import dataclass, field
from typing import Dict, List

from app.draft import CLOSING, DECLINE_TEXT, GREETING, section_texts

_CITATION = re.compile(r"\[(KB-\d+)\]")


@dataclass(frozen=True)
class Validation:
    ok: bool
    problems: List[str] = field(default_factory=list)
    citations: List[str] = field(default_factory=list)   # section IDs cited, in order, no repeats


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def validate_draft(draft: str, sections: Dict[str, str] = None) -> Validation:
    sections = sections if sections is not None else section_texts()
    problems: List[str] = []
    if not draft.startswith(GREETING):
        problems.append("The draft does not start with the standard greeting.")
    if not draft.endswith(CLOSING):
        problems.append("The draft does not end with the standard closing.")
    body = draft
    if draft.startswith(GREETING):
        body = body[len(GREETING):]
    if body.endswith(CLOSING):
        body = body[: -len(CLOSING)]

    # Cut the body at every citation: [text, id, text, id, ..., leftover text]
    pieces = _CITATION.split(body)
    texts, ids = pieces[0::2], pieces[1::2]
    if not ids:
        problems.append("The draft cites no section of the manual.")
    if _squash(texts[-1]):
        problems.append(f"Text without a citation: \"{_squash(texts[-1])[:60]}\".")
    cited: List[str] = []
    for sentence, section_id in zip(texts[:-1], ids):
        sentence = _squash(sentence)
        if section_id not in cited:
            cited.append(section_id)
        if section_id not in sections:
            problems.append(f"{section_id} is not a section of the manual.")
        elif not sentence:
            problems.append(f"An empty sentence is cited as {section_id}.")
        elif sentence not in _squash(sections[section_id]):
            problems.append(f"The sentence \"{sentence[:60]}\" is not in {section_id}.")
    return Validation(not problems, problems, cited)


def validate_decline(text: str) -> Validation:
    """A suggested decline must not cite the manual: it answers nothing."""
    cited = _CITATION.findall(text)
    if cited:
        return Validation(False, ["A decline must not cite the manual."], cited)
    return Validation(True, [], [])
