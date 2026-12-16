"""Search the manual (BM25) and check that the best match really covers the question.

Two separate jobs, because one number is not enough:

1. SEARCH.  `search` ranks the manual's sections for a question with BM25, a classic
   word-matching score: a word counts for more when it is rare in the manual, and a
   long section does not win just by containing more words.

   Synonyms: a customer says "refresh", the manual says "sync". A short list of word groups (data/synonyms.json,
   plus the knowledge base's own synonyms.json) lets a section that uses a group-mate match at 70 % weight, and
   stops a group-mate from counting as an unknown topic word. Nothing is guessed: a word is only a synonym if
   somebody wrote it into a group.

2. COVERAGE.  `check_coverage` asks a different question: "does the best section actually
   cover what was asked?" BM25 cannot tell, because it only rewards the words that DO match.
   "Does Orbitly sync with Apple iCloud Calendar?" matches KB-204 on "sync" and "calendar"
   and scores well, while "Apple" and "iCloud" appear nowhere in the manual. So the check
   looks at the words that did NOT match:

     - a question word the manual has never seen (nor any synonym of it, see data/synonyms.json), and
       that is not an everyday filler word, is a topic the manual may not cover  ->  not covered
     - a best score below MIN_SCORE means almost nothing matched  ->  not covered

The safety choice behind it: with a human always reviewing, a needless "not covered" costs the
agent a few minutes, while a wrong confident draft can reach a customer. So when in doubt,
the check says "not covered". The price is that some answerable tickets are held back.

Pure Python, no libraries. Thresholds are tuned on the 34 example cases, so they must be
re-checked on tickets that were not used to set them.
"""
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from app.kb import load_articles
from app.profile import SYNONYM_GROUPS

# ---- tuning knobs (tuned on the example cases: see the README before trusting them) ----
K1 = 1.5            # how quickly repeating a word stops adding score
B = 0.75            # how strongly long sections are penalised
TITLE_BOOST = 2     # a word in a section title counts as if it appeared this many times
# A question with fewer distinct topic words than this is too thin to call "covered" ("error", "seats"),
# however well one word matches a title in a large manual.
MIN_SPECIFIC_WORDS = 2
MIN_SCORE = 5.0     # best BM25 score below this: almost nothing matched
TOP_K = 3
SYNONYM_WEIGHT = 0.7    # a section that has a synonym of a question word counts 70 % as much as the exact word

# Words that say nothing about the topic.
STOPWORDS = set("""
a about above after again against all also am an and any are as at be been before being below
between both but by can could did do does don down during each few for from further had has have
he her here him his how i if in into is it its just me more most my no not of off on once only or
other our out over own s same she should so some such t than that the their them then there these
they this to too under until up us very was we were what when where which while who why will with
would you your
""".split())

# Everyday words that show up in tickets but name no feature or product topic.
# Without this list, "never", "still" or "often" would count as topics the manual lacks.
FILLER = set("""
get got getting gets never still since please help want need know say way wrong right work working
works try tried issue problem problems anymore really come comes came often ages yesterday today
tomorrow week weeks day days time times morning another every always already ever say tell
thanks thank hello hi hey sorry able like use used using see seems seem take takes took make makes
made new old good bad better best first last next many much lot lots thing things something
anything someone anyone nobody everyone team
question questions ask asking employee employees staff people everybody colleague
quick quickly guys folks workspace
""".split())

# More everyday words, found when the real Orbitly manual met real-sounding tickets: contractions typed without
# an apostrophe, days and months, family and daily-life words, and common verbs and adverbs. None of them names
# a feature, so "my wife", "on Tuesday" or "it won't work anyway" no longer count as topics the manual lacks.
# A feature or product word (iCloud, offline, GraphQL, SLA, region) must never be added here: those are exactly
# the words the coverage check exists to catch.
EVERYDAY = set("""
doesn didn isn aren wasn weren couldn wouldn shouldn hasn haven hadn won
cant wont doesnt didnt isnt arent dont couldnt shouldnt wouldnt havent hasnt wasnt werent
look looking looked find found finding put call called calling let lets keep keeps kept stop stopped
start started happen happened happens mean means meant give gave check checked wait waited ended
completely anyway actually maybe probably suddenly yet soon later again ago apart instead
enough almost quite rather somehow somewhere everywhere anywhere nothing everything
monday tuesday wednesday thursday friday saturday sunday weekend weekends
january february march april may june july august september october november december
afternoon evening tonight tonite midnight noon
ok okay screenshot screenshots error errors click clicked clicking tap tapped tapping press pressed pressing
wife husband partner mum mom dad mother father friend friends family boss manager kids kid child
compare compared comparing comparison different differently differ differs
""".split())

# Customer words for something the manual names differently. Applied to the ticket's words only.
SYNONYMS = {"bump": "change", "dump": "export", "resend": "retry", "deputy": "admin"}


def _stem(word: str) -> str:
    """Very light stemming so 'resyncing', 'resynced' and 'resync' match."""
    for suffix in ("ing", "es", "ed", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    if word.endswith("e") and len(word) > 3:
        word = word[:-1]
    return word


FILLER_STEMS = {_stem(word) for word in FILLER | EVERYDAY}


def synonym_map(groups: List[List[str]]) -> Dict[str, frozenset]:
    """{stem: the stems of every word that shares a group with it}. Two groups that share a word are not merged:
    each word only reaches its own groups' members, so one loose word cannot chain unrelated topics together."""
    reach: Dict[str, set] = {}
    for group in groups:
        stems = {_stem(word) for word in group}
        for stem in stems:
            reach.setdefault(stem, set()).update(stems - {stem})
    return {stem: frozenset(others) for stem, others in reach.items() if others}


def terms(text: str, drop_filler: bool = False) -> List[Tuple[str, str]]:
    """[(stem, word as written)] for the meaningful words in a text."""
    # "we're", "I've", "can't": drop the tail after the apostrophe so "re", "ve" and "t" are not words
    text = re.sub(r"'[a-z]+", "", text.lower().replace("’", "'"))
    out = []
    for word in re.findall(r"[a-z0-9]+", text):
        word = SYNONYMS.get(word, word)
        stem = _stem(word)
        if word in STOPWORDS or (drop_filler and stem in FILLER_STEMS):
            continue
        out.append((stem, word))
    return out


@dataclass(frozen=True)
class Hit:
    id: str
    title: str
    score: float
    matched: List[str]      # question words found in this section, as written


@dataclass(frozen=True)
class Coverage:
    covered: bool
    reason: str             # "covered" | "no_match" | "unknown_terms"
    summary: str
    best_score: float
    unknown: List[str]      # question words the manual has never seen
    matched: List[str]      # question words found in the best section


class Index:
    """BM25 over the manual: one document per section (title counted extra)."""

    def __init__(self, articles: Optional[List[Dict]] = None, min_score: float = MIN_SCORE,
                 synonyms: Optional[List[List[str]]] = None):
        self.min_score = min_score
        self.syn = synonym_map(SYNONYM_GROUPS if synonyms is None else synonyms)
        articles = articles if articles is not None else load_articles()["articles"]
        self.titles = {a["id"]: a["title"] for a in articles}
        self.docs: Dict[str, List[str]] = {}
        for a in articles:
            title = [s for s, _ in terms(a["title"])]
            body = [s for s, _ in terms(" ".join(a["paragraphs"]))]
            self.docs[a["id"]] = title * TITLE_BOOST + body
        self.n = len(self.docs)
        self.avg_len = sum(len(d) for d in self.docs.values()) / max(self.n, 1)
        self.df = Counter(stem for d in self.docs.values() for stem in set(d))

    def _idf(self, stem: str) -> float:
        df = self.df[stem]
        return math.log(1 + (self.n - df + 0.5) / (df + 0.5))

    def _weights(self, query: List[str]) -> Dict[str, float]:
        """Each question word counts 1. A synonym that the manual uses counts SYNONYM_WEIGHT, unless the question
        already has that word itself."""
        weights = {stem: 1.0 for stem in query}
        for stem in query:
            for other in self.syn.get(stem, ()):
                if self.df[other] and other not in weights:
                    weights[other] = SYNONYM_WEIGHT
        return weights

    def _known(self, stem: str) -> bool:
        """The manual uses this word, or a word that means the same."""
        return bool(self.df[stem]) or any(self.df[other] for other in self.syn.get(stem, ()))

    def _score(self, query: Dict[str, float], doc_id: str) -> float:
        counts = Counter(self.docs[doc_id])
        length = len(self.docs[doc_id])
        score = 0.0
        for stem, weight in query.items():
            tf = counts.get(stem, 0)
            if tf:
                score += weight * self._idf(stem) * tf * (K1 + 1) / (tf + K1 * (1 - B + B * length / self.avg_len))
        return score

    def search(self, question: str, k: int = TOP_K) -> List[Hit]:
        query = terms(question)
        weights = self._weights([s for s, _ in query])
        ranked = sorted(self.docs, key=lambda d: (-self._score(weights, d), d))
        hits = []
        for doc_id in ranked[:k]:
            present = set(self.docs[doc_id])
            matched = sorted({w for s, w in query if s in present or any(o in present for o in self.syn.get(s, ()))})
            hits.append(Hit(doc_id, self.titles[doc_id], round(self._score(weights, doc_id), 2), matched))
        return hits

    def check_coverage(self, question: str, hits: Optional[List[Hit]] = None) -> Coverage:
        hits = hits if hits is not None else self.search(question)
        specific = {stem for stem, _ in terms(question, drop_filler=True)}
        if not hits or hits[0].score < self.min_score or len(specific) < MIN_SPECIFIC_WORDS:
            best = hits[0].score if hits else 0.0
            return Coverage(False, "no_match",
                            "Almost none of the question's words appear in the manual.", best, [], [])
        # Words the whole manual has never seen. Digits ("2,000", "9am") and everyday filler are ignored.
        unknown = []
        for stem, word in terms(question, drop_filler=True):
            if not self._known(stem) and not any(ch.isdigit() for ch in word) and word not in unknown:
                unknown.append(word)
        if unknown:
            return Coverage(False, "unknown_terms",
                            "The manual never mentions: " + ", ".join(unknown) + ".",
                            hits[0].score, unknown, hits[0].matched)
        return Coverage(True, "covered",
                        f"{hits[0].id} matches the question and every topic word in it is known to the manual.",
                        hits[0].score, [], hits[0].matched)


_INDEX: Optional[Index] = None


def default_index() -> Index:
    """The index over the real manual, built once."""
    global _INDEX
    if _INDEX is None:
        _INDEX = Index()
    return _INDEX
