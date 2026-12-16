"""Write the reply a person will review: an extractive draft, built from the manual only.

"Extractive" means the drafter does not compose sentences. It copies whole sentences out of ONE
manual section, word for word, and puts the section's ID after each of them:

    The reset link is sent by email and stays valid for 60 minutes. [KB-102]

Why this is the v0.1 baseline: every claim in the draft is, by construction, a claim the manual
makes. It cannot invent a number or promise something the manual does not say. The price is a
stiff reply that may include a sentence the customer did not need, and it can only use one
section (a ticket that asks two things gets an answer to one; the person adds the rest).
A language model can later replace `write_draft`; the checker in app/validator.py is what keeps
such a drafter honest.

Which sentences? A section of up to MAX_SENTENCES sentences is used whole: every manual section is
a short answer to one question, and the whole of it, in the manual's own order, reads as an answer
(picking single sentences out of it produced replies that skipped the point). A longer section gives
its first sentence, which states the answer, plus the sentences that share the most words with the
question (same word matching as the search), MAX_SENTENCES in all, kept in the order of the manual.

The greeting and the closing are fixed text that makes no claim about the product or the account.
"""
import re
from functools import lru_cache
from typing import Dict, List

from app.kb import load_articles
from app.profile import BRAND, DECLINE_TOPICS
from app.retrieval import terms

MAX_SENTENCES = 4

GREETING = f"Hello,\n\nThanks for contacting {BRAND} support."
CLOSING = f"Please let us know if anything here is unclear.\n\n{BRAND} Support"

DECLINE_TEXT = (
    f"Hello,\n\nThanks for getting in touch. This desk helps with questions about using {BRAND}, "
    f"such as {DECLINE_TOPICS}, and this request is about something else. "
    f"If you have a question about {BRAND} itself, we are glad to help.\n\n{BRAND} Support"
)

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z(])")


@lru_cache(maxsize=1)
def section_texts() -> Dict[str, str]:
    """{section id: the section's text, paragraphs joined by a space}."""
    return {a["id"]: " ".join(a["paragraphs"]) for a in load_articles()["articles"]}


def split_sentences(text: str) -> List[str]:
    return [s.strip() for s in _SENTENCE_END.split(text) if s.strip()]


def pick_sentences(question: str, section_text: str) -> List[str]:
    sentences = split_sentences(section_text)
    if len(sentences) <= MAX_SENTENCES:
        return sentences
    wanted = {stem for stem, _ in terms(question, drop_filler=True)}
    scored = []
    for position, sentence in enumerate(sentences[1:], start=1):
        overlap = len(wanted & {stem for stem, _ in terms(sentence)})
        scored.append((overlap, position, sentence))
    best = sorted((s for s in scored if s[0] > 0), key=lambda s: (-s[0], s[1]))[:MAX_SENTENCES - 1]
    chosen = [(0, sentences[0])] + [(position, sentence) for _, position, sentence in best]
    return [sentence for _, sentence in sorted(chosen)]


def write_draft(question: str, section_id: str) -> str:
    """The customer-facing draft for one section, every sentence followed by its citation."""
    sentences = pick_sentences(question, section_texts()[section_id])
    body = "\n".join(f"{sentence} [{section_id}]" for sentence in sentences)
    return f"{GREETING}\n\n{body}\n\n{CLOSING}"


def customer_copy(draft: str) -> str:
    """The draft as the customer would read it: citation markers removed, sentences in one paragraph.

    The agent reviews the version WITH markers. This copy is what goes out once the agent approves.
    """
    start, end = draft.index(GREETING) + len(GREETING), draft.rindex(CLOSING)
    sentences = [re.sub(r"\s*\[KB-\d+\]\s*$", "", line).strip() for line in draft[start:end].strip().splitlines()]
    return f"{GREETING}\n\n{' '.join(sentences)}\n\n{CLOSING}"
