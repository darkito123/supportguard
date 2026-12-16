"""A small meaning check for the manual: does a held-back ticket really mean something the manual answers?

WHY IT EXISTS
The word check in app/retrieval.py holds a ticket back when it uses a topic word the manual never mentions.
That is the right safety net (it is what stops "Does Orbitly sync with Apple iCloud Calendar?" from being
answered with the Google Calendar section). The price is that an answerable ticket such as "I'm on holiday in
Thailand and the times are 6 hours off" is also held back, because the manual says "time zone", not "Thailand".

WHAT IT DOES
A small embedding model (all-MiniLM-L6-v2, about 90 MB, runs on a plain CPU in milliseconds) turns text into a
list of numbers so that texts with a similar meaning get similar numbers. It only ever COMPARES; it writes
nothing. The reply stays the extractive draft (app/draft.py), checked word for word against the manual.

A held-back ticket is released only when ALL of these hold (see `judge`):
  1. the meaning search and the word search agree on the same best section,
  2. the ticket is clearly close to that section (SECTION_COSINE) and clearly closer than to the next one,
  3. every word the manual never mentions has a near neighbour among the section's own words (WORD_COSINE).
Rule 3 is the one that keeps the iCloud trap closed: "icloud" has no neighbour in the Google Calendar section.

SAFE BY DEFAULT
  - No model files, no onnxruntime, or no thresholds set: this module does nothing and the pipeline behaves
    exactly as before. The model is optional and lives in models/ (not in git).
  - Shadow mode: while the thresholds in data/semantic.json are null, the check still runs and writes what it
    WOULD have decided into the trace, but changes nothing. Thresholds are set from `python -m evals.semantic_report`,
    which prints the numbers for every example, including the hallucination traps.

Pure Python plus numpy and onnxruntime. The tokenizer is a small WordPiece implementation of the BERT one.
"""
import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from app.retrieval import STOPWORDS

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL_DIR = ROOT / "models" / "minilm"
CONFIG_FILE = ROOT / "data" / "semantic.json"
MAX_TOKENS = 128


# ---------------------------------------------------------------- tokenizer (BERT uncased WordPiece)
class WordPiece:
    def __init__(self, vocab: Dict[str, int], max_tokens: int = MAX_TOKENS):
        self.vocab = vocab
        self.max_tokens = max_tokens
        self.unk, self.cls, self.sep, self.pad = (vocab.get(t) for t in ("[UNK]", "[CLS]", "[SEP]", "[PAD]"))
        if None in (self.unk, self.cls, self.sep):
            raise ValueError("vocab.txt is missing [UNK], [CLS] or [SEP]: this is not a BERT vocabulary")
        self.pad = self.pad if self.pad is not None else 0

    @classmethod
    def from_file(cls, path: Path) -> "WordPiece":
        words = path.read_text(encoding="utf-8").splitlines()
        return cls({word: i for i, word in enumerate(words)})

    @staticmethod
    def _words(text: str) -> List[str]:
        text = unicodedata.normalize("NFD", text.lower())
        text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
        return re.findall(r"[a-z0-9]+|[^\sa-z0-9]", text)

    def _pieces(self, word: str) -> List[int]:
        if len(word) > 100:
            return [self.unk]
        out, start = [], 0
        while start < len(word):
            end, found = len(word), None
            while start < end:
                piece = word[start:end] if start == 0 else "##" + word[start:end]
                if piece in self.vocab:
                    found = self.vocab[piece]
                    break
                end -= 1
            if found is None:
                return [self.unk]
            out.append(found)
            start = end
        return out

    def encode(self, text: str) -> List[int]:
        ids: List[int] = []
        for word in self._words(text):
            ids.extend(self._pieces(word))
        ids = ids[: self.max_tokens - 2]
        return [self.cls] + ids + [self.sep]


# ---------------------------------------------------------------- the embedding model
class OnnxEmbedder:
    """Sentence embeddings from an ONNX export of a BERT-style model: mean pooling, then unit length."""

    def __init__(self, model_dir: Path):
        import numpy as np
        import onnxruntime as ort
        self.np = np
        self.tok = WordPiece.from_file(model_dir / "vocab.txt")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(model_dir / "model.onnx"), options,
                                            providers=["CPUExecutionProvider"])
        self.input_names = {i.name for i in self.session.get_inputs()}

    def embed(self, texts: Sequence[str]):
        np = self.np
        encoded = [self.tok.encode(t) for t in texts]
        width = max(len(e) for e in encoded)
        ids = np.full((len(encoded), width), self.tok.pad, dtype=np.int64)
        mask = np.zeros((len(encoded), width), dtype=np.int64)
        for row, e in enumerate(encoded):
            ids[row, : len(e)] = e
            mask[row, : len(e)] = 1
        feeds = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.input_names:
            feeds["token_type_ids"] = np.zeros_like(ids)
        hidden = self.session.run(None, feeds)[0]
        if hidden.ndim == 3:
            weights = mask[:, :, None].astype(hidden.dtype)
            hidden = (hidden * weights).sum(axis=1) / np.maximum(weights.sum(axis=1), 1e-9)
        norms = np.linalg.norm(hidden, axis=1, keepdims=True)
        return hidden / np.maximum(norms, 1e-9)


# Prompt prefixes the newer models were trained with: (for a question, for a document). Without them quality drops.
_PREFIXES = (
    ("embeddinggemma", ("task: search result | query: ", "title: none | text: ")),
    ("qwen3-embedding", ("Instruct: Given a customer support question, retrieve the manual section that answers it\n"
                         "Query: ", "")),
    ("nomic-embed", ("search_query: ", "search_document: ")),
    ("harrier", ("", "")),
    ("bge", ("Represent this sentence for searching relevant passages: ", "")),
    ("mxbai", ("Represent this sentence for searching relevant passages: ", "")),
)


class OllamaEmbedder:
    """Embeddings from a model served by Ollama (the same local Ollama as the language model; nothing leaves the PC)."""

    def __init__(self, name: str, host: str = "http://localhost:11434", timeout: float = 120.0):
        import numpy as np
        self.np = np
        self.name, self.host, self.timeout = name, host.rstrip("/"), timeout
        self.query_prefix, self.doc_prefix = next((p for key, p in _PREFIXES if key in name.lower()), ("", ""))

    def _call(self, texts: Sequence[str]):
        import urllib.request
        body = json.dumps({"model": self.name, "input": list(texts)}).encode("utf-8")
        request = urllib.request.Request(self.host + "/api/embed", data=body, method="POST",
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=self.timeout) as response:   # noqa: S310 (own machine)
            vectors = self.np.array(json.loads(response.read())["embeddings"], dtype="float64")
        return vectors / self.np.maximum(self.np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)

    def embed(self, texts: Sequence[str]):
        return self._call(texts)

    def embed_query(self, texts: Sequence[str]):
        return self._call([self.query_prefix + t for t in texts])

    def embed_document(self, texts: Sequence[str]):
        return self._call([self.doc_prefix + t for t in texts])


def load_embedders(model_dir: Optional[Path] = None) -> list:
    """Every embedder asked for. SUPPORTGUARD_EMBEDDINGS may list several, separated by commas, for example
    ollama:embeddinggemma,ollama:qwen3-embedding:0.6b : each one ranks the manual and the rankings are combined."""
    choices = [c.strip() for c in os.environ.get("SUPPORTGUARD_EMBEDDINGS", "").split(",") if c.strip()]
    if len(choices) <= 1:
        one = load_embedder(model_dir)
        return [one] if one is not None else []
    out = []
    for choice in choices:
        saved = os.environ.get("SUPPORTGUARD_EMBEDDINGS")
        os.environ["SUPPORTGUARD_EMBEDDINGS"] = choice
        try:
            embedder = load_embedder(model_dir)
        finally:
            os.environ["SUPPORTGUARD_EMBEDDINGS"] = saved
        if embedder is not None:
            out.append(embedder)
    return out


def load_embedder(model_dir: Optional[Path] = None):
    """One embedder, or None when none is set up (the normal case on a fresh clone).

    SUPPORTGUARD_EMBEDDINGS=ollama:embeddinggemma   a model served by your Ollama (OLLAMA_HOST as for the language model)
    SUPPORTGUARD_EMBEDDINGS=off                     never
    otherwise                                       an ONNX model in models/minilm (or SUPPORTGUARD_EMBEDDINGS_DIR)
    """
    choice = os.environ.get("SUPPORTGUARD_EMBEDDINGS", "").strip()
    if choice.lower() in ("off", "0", "no"):
        return None
    if choice.lower().startswith("ollama:") and len(choice) > len("ollama:"):
        host = os.environ.get("OLLAMA_HOST", "http://localhost:11434").strip() or "http://localhost:11434"
        try:
            return OllamaEmbedder(choice[len("ollama:"):], host if host.startswith("http") else "http://" + host)
        except Exception:
            return None
    folder = Path(model_dir or os.environ.get("SUPPORTGUARD_EMBEDDINGS_DIR") or DEFAULT_MODEL_DIR)
    if not (folder / "model.onnx").is_file() or not (folder / "vocab.txt").is_file():
        return None
    try:
        return OnnxEmbedder(folder)
    except Exception:  # missing onnxruntime/numpy, a broken file: behave as if the model were not there
        return None


# ---------------------------------------------------------------- thresholds
@dataclass(frozen=True)
class Thresholds:
    section_cosine: Optional[float] = None   # ticket to best section, at least this close
    margin: Optional[float] = None           # ... and this much closer than to the next section
    word_cosine: Optional[float] = None      # each unknown word, at least this close to a word of the section

    @property
    def active(self) -> bool:
        return None not in (self.section_cosine, self.margin, self.word_cosine)


def load_thresholds(path: Path = CONFIG_FILE) -> Thresholds:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Thresholds()
    return Thresholds(data.get("section_cosine"), data.get("margin"), data.get("word_cosine"))


# ---------------------------------------------------------------- the check
@dataclass
class Verdict:
    release: bool                    # True only when the thresholds are set AND every rule holds
    shadow: bool                     # thresholds not set yet: numbers only, no effect
    section: Optional[str]           # the section the meaning search picked
    section_cosine: float
    margin: float
    agrees: bool                     # meaning search and word search picked the same section
    words: Dict[str, float] = field(default_factory=dict)   # unknown word -> cosine to its closest section word
    detail: str = ""


# The word search is the weakest ranker on tickets that use other words than the manual (it put the right section
# first for 5 of 14 such tickets, the embedding models for 9 to 11), so it counts half as much as one model.
LEXICAL_WEIGHT = 0.5


def rrf(rankings: Sequence[Sequence[str]], k: int = 10, weights: Optional[Sequence[float]] = None) -> List[str]:
    """Reciprocal rank fusion: each ranking gives a section weight/(k+rank); the sums decide. A section that several
    rankers put near the top beats one that a single ranker loves. Ties keep the first ranking's order."""
    weights = weights or [1.0] * len(rankings)
    score: Dict[str, float] = {}
    for ranking, weight in zip(rankings, weights):
        for position, section in enumerate(ranking, start=1):
            score[section] = score.get(section, 0.0) + weight / (k + position)
    order = {section: i for i, section in enumerate(rankings[0])}
    return sorted(score, key=lambda sec: (-score[sec], order.get(sec, 10 ** 6)))


def _section_words(text: str) -> List[str]:
    seen, out = set(), []
    for word in re.findall(r"[a-z][a-z0-9]{2,}", text.lower()):
        if word not in STOPWORDS and word not in seen:
            seen.add(word)
            out.append(word)
    return out


class SemanticIndex:
    def __init__(self, embedder, articles: List[Dict], thresholds: Optional[Thresholds] = None):
        self.embedder = embedder
        self.thresholds = thresholds if thresholds is not None else load_thresholds()
        self.ids = [a["id"] for a in articles]
        self.texts = {a["id"]: a["title"] + ". " + " ".join(a["paragraphs"]) for a in articles}
        self.vectors = getattr(embedder, "embed_document", embedder.embed)([self.texts[i] for i in self.ids])

    def rank(self, question: str):
        scores = self.vectors @ getattr(self.embedder, "embed_query", self.embedder.embed)([question])[0]
        order = sorted(range(len(self.ids)), key=lambda i: -float(scores[i]))
        return [(self.ids[i], float(scores[i])) for i in order]

    def ids_ranked(self, question: str) -> List[str]:
        return [section for section, _ in self.rank(question)]

    def fused_ranking(self, question: str, lexical_ids: Sequence[str]) -> List[str]:
        """The word search's ranking and this model's ranking, combined."""
        return rrf([list(lexical_ids), self.ids_ranked(question)], weights=[LEXICAL_WEIGHT, 1.0])

    def word_neighbours(self, unknown: Sequence[str], section_id: str) -> Dict[str, float]:
        words = _section_words(self.texts[section_id])
        if not unknown or not words:
            return {w: 0.0 for w in unknown}
        vectors = self.embedder.embed(list(unknown) + words)
        left, right = vectors[: len(unknown)], vectors[len(unknown):]
        sims = left @ right.T
        return {w: float(sims[i].max()) for i, w in enumerate(unknown)}

    def judge(self, question: str, unknown: Sequence[str], lexical_best: str) -> Verdict:
        ranked = self.rank(question)
        (best, top), second = ranked[0], (ranked[1][1] if len(ranked) > 1 else 0.0)
        margin = top - second
        agrees = best == lexical_best
        words = self.word_neighbours(unknown, best) if agrees else {}
        t = self.thresholds
        if not t.active:
            return Verdict(False, True, best, top, margin, agrees, words,
                           "Shadow mode: the thresholds are not set yet, so this changed nothing.")
        problems = []
        if not agrees:
            problems.append(f"the meaning search picked {best}, the word search picked {lexical_best}")
        if top < t.section_cosine:
            problems.append(f"the ticket is not close enough to {best} ({top:.2f} < {t.section_cosine})")
        if margin < t.margin:
            problems.append(f"{best} is not clearly closer than the next section (margin {margin:.2f} < {t.margin})")
        far = [w for w, c in words.items() if c < t.word_cosine]
        if far:
            problems.append("no word like " + ", ".join(far) + " in the section")
        if problems:
            return Verdict(False, False, best, top, margin, agrees, words, "Not released: " + "; ".join(problems) + ".")
        return Verdict(True, False, best, top, margin, agrees, words,
                       f"Released: the ticket means what {best} answers, and every unfamiliar word has a close "
                       f"neighbour in that section.")


class Ensemble:
    """Several embedding models together. The release check (`judge`) uses the first; the fused ranking uses all."""

    def __init__(self, indexes: List[SemanticIndex]):
        self.indexes = indexes

    def judge(self, question, unknown, lexical_best):
        return self.indexes[0].judge(question, unknown, lexical_best)

    def fused_ranking(self, question: str, lexical_ids: Sequence[str]) -> List[str]:
        return rrf([list(lexical_ids)] + [ix.ids_ranked(question) for ix in self.indexes],
                   weights=[LEXICAL_WEIGHT] + [1.0] * len(self.indexes))


_SEMANTIC = None
_TRIED = False


def default_semantic():
    """The meaning index over the real manual, built once; None when no embedding model is set up or reachable."""
    global _SEMANTIC, _TRIED
    if not _TRIED:
        _TRIED = True
        from app.kb import load_articles
        indexes = []
        for embedder in load_embedders():
            try:
                indexes.append(SemanticIndex(embedder, load_articles()["articles"]))
            except Exception:          # Ollama is off or the model is not pulled: leave this one out
                continue
        if indexes:
            _SEMANTIC = indexes[0] if len(indexes) == 1 else Ensemble(indexes)
    return _SEMANTIC
