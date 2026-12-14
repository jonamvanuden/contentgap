"""Step 6 — Classify: what kind of gap does a search phrase have?

Per phrase:
  1. Search under 4 minutes (100 units) + relevance  ->  how many relevant Shorts exist?
  2. Enough relevant Shorts?  ->  "covered", stop (no second search spent)
  3. Otherwise search all lengths (100 units) + relevance  ->  is the topic answered long-form?

Gap types:
  covered        >= COVERED_FROM relevant Shorts (<= 60s) already answer it
  short_thin     some short answers exist, but too few or only 1-3 min videos: room for a real Short
  short_missing  answered long-form only, no short answer at all  ->  FORMAT GAP (best: proven topic)
  content_gap    nobody answers it, in any length  ->  CONTENT GAP

Run:  python -m gap.classify "claude code tutorial"
      python -m gap.classify --from demand.csv --top 10
"""
import argparse, csv, logging

from gap.relevance import add_relevance
from gap.supply import get_supply

log = logging.getLogger("gap")

COVERED_FROM = 2   # this many relevant Shorts (<= 60s) = covered


def _best_views(videos):
    views = [v["views"] for v in videos if v.get("views") is not None]
    return max(views) if views else None


def classify_phrase(phrase, lang="en", country="US", results=20):
    """Returns one result dict for the phrase."""
    short_search = add_relevance(phrase, get_supply(phrase, results, True, lang, country))
    shorts = [v for v in short_search if v["relevant"] and v["format"] == "short"]
    shortish = [v for v in short_search if v["relevant"] and v["format"] == "short-ish"]

    result = {
        "phrase": phrase,
        "relevant_shorts": len(shorts),
        "relevant_shortish": len(shortish),
        "relevant_long": None,          # None = normal search skipped (saved 100 units)
        "best_short_views": _best_views(shorts + shortish),
        "best_long_views": None,
        "units": 102,                   # search + details + channels (0 if cached)
    }

    if len(shorts) >= COVERED_FROM:
        result["gap_type"] = "covered"
        return result

    normal_search = add_relevance(phrase, get_supply(phrase, results, False, lang, country))
    longs = [v for v in normal_search if v["relevant"] and v["format"] == "long"]
    result["relevant_long"] = len(longs)
    result["best_long_views"] = _best_views(longs)
    result["units"] += 102

    if shorts or shortish:
        result["gap_type"] = "short_thin"
    elif longs:
        result["gap_type"] = "short_missing"
    else:
        result["gap_type"] = "content_gap"
    return result


def _fmt(n):
    return "-" if n is None else f"{n:,}"


def main():
    # only our own "gap" logger talks at INFO; libraries (httpx, huggingface, ...) only on warnings
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    logging.getLogger("gap").setLevel(logging.INFO)
    ap = argparse.ArgumentParser()
    ap.add_argument("phrases", nargs="*", help="phrases to classify")
    ap.add_argument("--from", dest="demand_csv", help="read phrases from demand.csv")
    ap.add_argument("--top", type=int, default=10, help="how many phrases from demand.csv")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--country", default="US")
    ap.add_argument("--out", default="gaps.csv")
    args = ap.parse_args()

    phrases = list(args.phrases)
    if args.demand_csv:
        with open(args.demand_csv, encoding="utf-8") as f:
            phrases += [row["phrase"] for row in csv.DictReader(f)][: args.top]
    if not phrases:
        ap.error("give phrases or --from demand.csv")

    rows = []
    for i, phrase in enumerate(phrases, 1):
        log.info("[%s/%s] %s", i, len(phrases), phrase)
        rows.append(classify_phrase(phrase, args.lang, args.country))

    print(f"\n{'gap_type':<14} {'shorts':>6} {'1-3min':>6} {'long':>5} {'best short':>12} {'best long':>12}  phrase")
    for r in rows:
        print(f"{r['gap_type']:<14} {r['relevant_shorts']:>6} {r['relevant_shortish']:>6} "
              f"{_fmt(r['relevant_long']):>5} {_fmt(r['best_short_views']):>12} {_fmt(r['best_long_views']):>12}  {r['phrase']}")

    with open(args.out, "w", newline="", encoding="utf-8") as f:
        fields = ["phrase", "gap_type", "relevant_shorts", "relevant_shortish", "relevant_long",
                  "best_short_views", "best_long_views", "units"]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n{len(rows)} phrases -> {args.out}  (max ~{sum(r['units'] for r in rows)} units, less if cached)")


if __name__ == "__main__":
    main()
