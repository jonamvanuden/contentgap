"""Step 5 — Relevance: does a video actually answer the search phrase?

Two stages:
  1. Embedding (fast, cheap): is the title on-topic at all?   score >= ON_TOPIC_FROM
  2. LLM judge (local Ollama): does it answer the search?     only for on-topic titles

The embedding knows the topic but not the intent: "Claude Code explained in 60s"
and "Claude Code 24/7 livestream" score almost the same. The judge fixes that.
If Ollama is down, we fall back to the embedding score (>= FALLBACK_RELEVANT_FROM).

Test:  python -m gap.relevance                      (scores supply.csv)
       python -m gap.relevance --as "claude code"   (score supply.csv titles against another phrase)
       python -m gap.relevance --no-judge           (embedding only)
"""
import argparse, csv
from collections import defaultdict
from functools import lru_cache

from gap.judge import judge_titles

MODEL_NAME = "intfloat/multilingual-e5-small"   # handles English + German
ON_TOPIC_FROM = 0.81                            # below = off-topic, judge skips it
                                                # calibrated 14 Dec: cats vs "claude code tutorial" = 0.757-0.802,
                                                # real Claude Code videos = 0.822-0.889
FALLBACK_RELEVANT_FROM = 0.85                   # only used when the judge is unavailable


@lru_cache(maxsize=1)
def _model():
    from sentence_transformers import SentenceTransformer  # slow import, load once
    try:
        return SentenceTransformer(MODEL_NAME, local_files_only=True)  # from disk, no network checks
    except Exception:
        return SentenceTransformer(MODEL_NAME)  # first run: download


def relevance_scores(phrase, titles):
    """Similarity of each title to the phrase, 0..1, same order as titles."""
    if not titles:
        return []
    model = _model()
    # e5 models expect these prefixes
    q = model.encode("query: " + phrase, normalize_embeddings=True, show_progress_bar=False)
    t = model.encode(["passage: " + title for title in titles], normalize_embeddings=True,
                     show_progress_bar=False)
    return [round(float(s), 3) for s in t @ q]


def add_relevance(phrase, videos, use_judge=True):
    """Adds to each video dict:
    relevance  embedding score 0..1
    on_topic   score >= ON_TOPIC_FROM
    judged     True/False from the LLM, None if not judged
    relevant   final answer: does this video answer the search?
    """
    scores = relevance_scores(phrase, [v["title"] for v in videos])
    for v, score in zip(videos, scores):
        v["relevance"] = score
        v["on_topic"] = score >= ON_TOPIC_FROM
        v["judged"] = None

    on_topic = [v for v in videos if v["on_topic"]]
    if use_judge and on_topic:
        for v, verdict in zip(on_topic, judge_titles(phrase, [v["title"] for v in on_topic])):
            v["judged"] = verdict

    for v in videos:
        if not v["on_topic"]:
            v["relevant"] = False
        elif v["judged"] is not None:
            v["relevant"] = v["judged"]
        else:
            v["relevant"] = v["relevance"] >= FALLBACK_RELEVANT_FROM
    return videos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="supply.csv")
    ap.add_argument("--as", dest="as_phrase", help="score titles against this phrase instead")
    ap.add_argument("--no-judge", action="store_true", help="embedding only, skip the LLM")
    args = ap.parse_args()

    by_phrase = defaultdict(list)
    with open(args.file, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            by_phrase[row["phrase"]].append(row)

    for phrase, videos in by_phrase.items():
        target = args.as_phrase or phrase
        add_relevance(target, videos, use_judge=not args.no_judge)
        hits = sum(v["relevant"] for v in videos)
        print(f"\n=== {target}: {hits}/{len(videos)} relevant (on-topic from {ON_TOPIC_FROM}) ===")
        print("score  topic  judge  RESULT  format     title")
        for v in sorted(videos, key=lambda v: v["relevance"], reverse=True):
            topic = "on " if v["on_topic"] else "off"
            judge = {True: "yes", False: "no ", None: " - "}[v["judged"]]
            result = "YES" if v["relevant"] else " - "
            print(f"{v['relevance']:.3f}  {topic}    {judge}    {result}    {v['format']:<9}  {v['title'][:60]}")


if __name__ == "__main__":
    main()
