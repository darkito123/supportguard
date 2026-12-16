"""The meaning check (app/semantic.py). A fake embedder stands in for the real model, so these tests check the
RULES for releasing a held-back ticket, not the model. The real model is judged by evals/semantic_report.py."""
import hashlib
import re

import pytest

np = pytest.importorskip("numpy", reason="numpy is optional (requirements-semantic.txt)")

from app import triage as triage_module
from app.cases import find_case
from app.db import connect, init_db
from app.demo import run_demo
from app.kb import load_articles
from app.retrieval import STOPWORDS
from app.semantic import SemanticIndex, Thresholds, WordPiece, load_embedder, load_thresholds

# words the fake model treats as near neighbours, the way a real model would
NEAR = {"lisbon": "region", "remote": "colleagues", "thailand": "region"}


class FakeEmbedder:
    """One dimension per content word (near words share one), so cosine is overlap of meaning-bearing words."""

    def _dim(self, word):
        return int(hashlib.md5(NEAR.get(word, word).encode()).hexdigest()[:6], 16) % 4096

    def embed(self, texts):
        out = np.zeros((len(texts), 4096))
        for row, text in enumerate(texts):
            for w in re.findall(r"[a-z]+", text.lower()):
                if w not in STOPWORDS and len(w) > 2:
                    out[row, self._dim(w)] += 1.0
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


ARTICLES = load_articles()["articles"]
STRICT = Thresholds(section_cosine=0.15, margin=0.01, word_cosine=0.9)
LISBON = "Wrong times for remote team Shifts show up an hour off for our colleagues in Lisbon."
ICLOUD = "Does Orbitly sync with Apple iCloud Calendar?"


def index(thresholds):
    return SemanticIndex(FakeEmbedder(), ARTICLES, thresholds)


def test_shadow_mode_reports_numbers_and_releases_nothing():
    verdict = index(Thresholds()).judge(LISBON, ["remote", "lisbon"], "KB-206")
    assert verdict.shadow and not verdict.release
    assert verdict.section == "KB-206" and verdict.words["lisbon"] > 0.9


def test_a_ticket_that_means_the_section_is_released():
    verdict = index(STRICT).judge(LISBON, ["remote", "lisbon"], "KB-206")
    assert verdict.release, verdict.detail


def test_an_unfamiliar_product_noun_keeps_the_ticket_held_back():
    # "icloud" has no neighbour among the words of the calendar section: the hallucination trap stays closed
    verdict = index(STRICT).judge(ICLOUD, ["apple", "icloud"], "KB-204")
    assert not verdict.release and "icloud" in verdict.detail


def test_the_meaning_search_must_agree_with_the_word_search():
    verdict = index(STRICT).judge(LISBON, ["remote", "lisbon"], "KB-301")
    assert not verdict.release and "word search picked KB-301" in verdict.detail


def test_a_weak_margin_is_not_released():
    thresholds = Thresholds(section_cosine=0.15, margin=0.9, word_cosine=0.9)
    assert not index(thresholds).judge(LISBON, ["remote", "lisbon"], "KB-206").release


def _triage(monkeypatch, thresholds, case_id="AC-06"):
    monkeypatch.setattr(triage_module, "default_semantic", lambda: index(thresholds))
    conn = connect(":memory:")
    init_db(conn)
    case = find_case(case_id)
    _, result = run_demo(conn, "s", {"case_id": case_id, **case["input"]})
    return result


def test_a_released_ticket_gets_the_normal_checked_extractive_draft(monkeypatch):
    result = _triage(monkeypatch, STRICT)
    assert result["decision"]["action"] == "answer"
    meaning = next(s for s in result["steps"] if s["id"] == "meaning")
    assert meaning["status"] == "done"
    validate = next(s for s in result["steps"] if s["id"] == "validate")
    assert validate["status"] == "done" and "[KB-206]" in result["case_file"]["draft"]


def test_in_shadow_mode_the_decision_is_unchanged_but_the_numbers_are_in_the_trace(monkeypatch):
    result = _triage(monkeypatch, Thresholds())
    assert result["decision"]["action"] == "escalate"
    meaning = next(s for s in result["steps"] if s["id"] == "meaning")
    assert meaning["status"] == "skipped" and "Shadow" in meaning["summary"]


def test_the_trap_case_stays_escalated_through_the_whole_pipeline(monkeypatch):
    result = _triage(monkeypatch, STRICT, case_id="HT-01")
    assert result["decision"]["action"] == "escalate"


def test_without_the_model_files_nothing_changes(tmp_path):
    assert load_embedder(tmp_path) is None


def test_thresholds_default_to_shadow_mode(tmp_path):
    assert not load_thresholds(tmp_path / "missing.json").active
    assert not load_thresholds().active  # the shipped file has them unset until they are calibrated


def test_wordpiece_splits_unknown_words_into_known_pieces():
    vocab = {t: i for i, t in enumerate(["[PAD]", "[UNK]", "[CLS]", "[SEP]", "time", "zone", "##s", "un", "##known"])}
    tok = WordPiece(vocab)
    assert tok.encode("Time zones!") == [2, 4, 5, 6, 1, 3]       # "!" is not in this tiny vocabulary
    assert tok.encode("unknown") == [2, 7, 8, 3]
    assert tok.encode("zzz") == [2, 1, 3]


def test_wordpiece_rejects_a_vocabulary_that_is_not_bert():
    with pytest.raises(ValueError):
        WordPiece({"hello": 0})


def test_ollama_embedder_uses_the_prefixes_of_its_model(monkeypatch):
    from app.semantic import OllamaEmbedder
    sent = []
    monkeypatch.setattr(OllamaEmbedder, "_call", lambda self, texts: sent.append(list(texts)) or np.ones((len(texts), 3)))
    gemma = OllamaEmbedder("embeddinggemma")
    gemma.embed_query(["hello"])
    gemma.embed_document(["manual"])
    assert sent == [["task: search result | query: hello"], ["title: none | text: manual"]]
    plain = OllamaEmbedder("some-other-model")
    plain.embed_query(["hello"])
    assert sent[-1] == ["hello"]


def test_embeddings_can_be_chosen_or_switched_off_by_environment(monkeypatch, tmp_path):
    from app.semantic import OllamaEmbedder
    monkeypatch.setenv("SUPPORTGUARD_EMBEDDINGS", "ollama:embeddinggemma")
    assert isinstance(load_embedder(tmp_path), OllamaEmbedder)
    monkeypatch.setenv("SUPPORTGUARD_EMBEDDINGS", "off")
    assert load_embedder(tmp_path) is None


def test_fusion_prefers_what_several_rankers_agree_on():
    from app.semantic import rrf
    assert rrf([["A", "B", "C"], ["B", "A", "C"], ["B", "C", "A"]])[0] == "B"
    # a lighter first ranking is outvoted by a heavier one, but still breaks a tie
    assert rrf([["A", "B"], ["B", "A"]], weights=[0.5, 1.0])[0] == "B"
    assert rrf([["A", "B"], ["B", "A"]])[0] == "A"
