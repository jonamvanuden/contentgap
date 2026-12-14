"""Step 2 — Demand: expand seed topics into real YouTube searches.

Only raw facts from YouTube autocomplete:
  best_rank = best position in the suggestion list (0 = top)
  hits      = in how many of our queries the phrase showed up

Run:  python -m gap.demand "claude code" --lang de --country DE
"""
import argparse, csv, logging, string

from gap.http import get_youtube_autocomplete_suggestions

QUESTION_PREFIXES = {
    "en": ["", "how to ", "why ", "what is ", "best "],
    "de": ["", "wie ", "warum ", "was ist ", "beste "],
}


def find_search_phrases(seed, lang="en", country="US", deep=False):
    """Returns {phrase: {"best_rank": 0-9, "hits": int}}"""
    seed = seed.strip().lower()
    letters = [""] + (list(string.ascii_lowercase) if deep else [])
    phrases = {}

    for prefix in QUESTION_PREFIXES.get(lang, QUESTION_PREFIXES["en"]):
        for letter in letters:
            query = f"{prefix}{seed} {letter}".strip()
            for rank, phrase in enumerate(get_youtube_autocomplete_suggestions(query, lang, country)):
                phrase = phrase.strip().lower()
                if phrase == seed or seed.split()[0] not in phrase:  # skip seed itself + off-topic
                    continue
                entry = phrases.setdefault(phrase, {"best_rank": rank, "hits": 0})
                entry["best_rank"] = min(entry["best_rank"], rank)
                entry["hits"] += 1
    return phrases


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("seeds", nargs="+", help='e.g. "claude code" "n8n"')
    ap.add_argument("--lang", default="en")
    ap.add_argument("--country", default="US")
    ap.add_argument("--deep", action="store_true", help="also try seed + a..z (slow)")
    ap.add_argument("--out", default="demand.csv")
    args = ap.parse_args()

    rows = []
    for seed in args.seeds:
        for phrase, entry in find_search_phrases(seed, args.lang, args.country, args.deep).items():
            rows.append({"seed": seed, "phrase": phrase, **entry})
    rows.sort(key=lambda r: (r["best_rank"], -r["hits"]))

    with open(args.out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["seed", "phrase", "best_rank", "hits"])
        writer.writeheader()
        writer.writerows(rows)

    print(f"{'rank':>4} {'hits':>4}  phrase")
    for r in rows[:20]:
        print(f"{r['best_rank']:>4} {r['hits']:>4}  {r['phrase']}")
    print(f"\n{len(rows)} phrases -> {args.out}")


if __name__ == "__main__":
    main()