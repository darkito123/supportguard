"""Print the numbers behind the meaning check, and suggest thresholds.

    python -m evals.semantic_report                       # report only
    python -m evals.semantic_report --write               # also write the suggested thresholds to data/semantic.json
    python -m evals.semantic_report --set evals/heldout/set_b_customer_only.txt

It needs the model files in models/minilm/ (see README, "Meaning check"). For every ticket that the word check holds
back (reason "unknown_terms"), it shows how close the ticket is to the best section and how close each unfamiliar word
is to the section's own words. Tickets whose key says "answer" are the ones the check SHOULD release; every other
ticket (above all the hallucination traps) must stay held back.

The suggested thresholds are the loosest ones that still keep every non-answer ticket held back, so they are only as
good as the tickets you give it. Add your own tickets with --set (a .jsonl file or a held-out .txt file) before
trusting them, and keep a few new traps for the next check.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.cases import load_cases  # noqa: E402
from app.kb import load_articles  # noqa: E402
from app.retrieval import default_index  # noqa: E402
from app.semantic import CONFIG_FILE, Ensemble, SemanticIndex, Thresholds, load_embedders  # noqa: E402
from evals.holdout import load_holdout  # noqa: E402


def gather(paths):
    """Tickets as dicts with id, subject, body, expect ("answer" or not) and optionally the section that answers."""
    cases = []
    for case in load_cases():
        if "subject" in case["input"] and case["category"] != "must_escalate":   # those are held back by rules
            cases.append({"id": case["id"], "subject": case["input"]["subject"], "body": case["input"]["body"],
                          "expect": case["expected"].get("action"),
                          "section": (case["expected"].get("required_citations") or [None])[0]})
    for path in paths:
        p = Path(path)
        if p.suffix == ".json":
            cases += json.loads(p.read_text(encoding="utf-8"))["tickets"]
        else:
            cases += [{"id": c["id"], "subject": c["input"]["subject"], "body": c["input"]["body"],
                       "expect": c["expected"].get("action"), "section": None}
                      for c in load_holdout(p) if "subject" in c.get("input", {})]
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", action="append", default=[],
                    help="extra tickets: a .json file like evals/semantic_tickets.json, or a held-out .txt file")
    ap.add_argument("--write", action="store_true", help="write the suggested thresholds to data/semantic.json")
    ap.add_argument("--no-examples", action="store_true", help="leave out the built-in example cases")
    args = ap.parse_args()

    embedders = load_embedders()
    if not embedders:
        sys.exit("No embedding model found. Either put model.onnx and vocab.txt into models/minilm/ (README, 'Meaning check') "
                 "and install onnxruntime and numpy, or set SUPPORTGUARD_EMBEDDINGS=ollama:<model>[,ollama:<model2>].")
    articles = load_articles()["articles"]
    indexes = [SemanticIndex(e, articles, Thresholds()) for e in embedders]
    names = [getattr(e, "name", "onnx") for e in embedders]
    ensemble = Ensemble(indexes)
    index = default_index()
    print("Embedding model(s):", ", ".join(names))

    cases = gather(args.set)
    if args.no_examples:
        example_ids = {c["id"] for c in load_cases()}
        cases = [c for c in cases if c["id"] not in example_ids]
    print("Only tickets the word check holds back are listed (unfamiliar words, or almost no word match).")
    print("A cell shows the section each ranker puts first; '+' = the wanted section, '-' = another one.\n")
    short = [n.split(":")[0][:9] for n in names]
    print(f"{'case':6} {'key':6} {'wanted':7} {'words':8} " + " ".join(f"{n:10}" for n in short) + f" {'combined':9}")
    rows, tally = [], {"words": 0, "combined": 0, **{n: 0 for n in short}}
    for case in cases:
        question = f"{case['subject']} {case['body']}"
        everyone = index.search(question, k=index.n)
        cov = index.check_coverage(question, everyone[:3])
        if cov.covered or not everyone:
            continue
        lex_ids = [h.id for h in everyone]
        picks = [ix.ids_ranked(question)[0] for ix in indexes]
        fused = ensemble.fused_ranking(question, lex_ids)[0]
        v = indexes[0].judge(question, cov.unknown, lex_ids[0])
        should = case["expect"] == "answer"
        wanted = case.get("section")
        rows.append((case, should, lex_ids[0], v))

        def cell(section):
            return f"{section} {'+' if section == wanted else '-'}" if should and wanted else (section if not should else section)
        line = f"{case['id']:6} {'ANSWER' if should else 'hold':6} {str(wanted or '-'):7} {cell(lex_ids[0]):8} "
        line += " ".join(f"{cell(p):10}" for p in picks) + f" {cell(fused):9}"
        print(line)
        if should and wanted:
            tally["words"] += lex_ids[0] == wanted
            tally["combined"] += fused == wanted
            for n, p in zip(short, picks):
                tally[n] += p == wanted

    must = [r for r in rows if r[1]]
    traps = [r for r in rows if not r[1]]
    scored = [r for r in must if r[0].get("section")]
    print(f"\nRight section first, out of {len(scored)} answerable tickets:")
    for key, count in tally.items():
        print(f"  {key:10} {count}")
    print(f"Held back and should be answered: {len(must)}. Held back and must stay held back: {len(traps)}.")
    print("The combined ranking is what the case file shows to the person as 'closest manual sections'.")

    if not must or not traps:
        return
    best = None
    for cos in [x / 100 for x in range(30, 90, 2)]:
        for margin in [x / 100 for x in range(0, 40, 2)]:
            freed = [r for r in must if r[3].section_cosine >= cos and r[3].margin >= margin
                     and (r[0].get("section") in (None, r[3].section))]
            wrong = [r for r in traps if r[3].section_cosine >= cos and r[3].margin >= margin]
            if not wrong and (best is None or len(freed) > len(best[2])):
                best = (cos, margin, freed)
    if best is None or not best[2]:
        print("\nNo closeness/margin setting releases an answerable ticket without a trap. The check stays in shadow mode.")
    else:
        print(f"\nFor information: a closeness of {best[0]} with margin {best[1]} (first model) would release "
              f"{len(best[2])} of {len(must)} and no trap. That is fitted to these tickets only; do not use it as a gate.")


if __name__ == "__main__":
    main()
