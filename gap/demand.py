"""Step 2 — Demand: expand seed topics into real YouTube searches.

Only raw facts from YouTube autocomplete:
  best_rank = best position in the suggestion list (0 = top)
  hits      = in how many of our queries the phrase showed up
  plain     = YouTube suggested it for the bare topic (no "how to"/"why" prefix from us)

Noise we drop (these made runs check phrases nobody searches):
  - echoes: autocomplete returns what we typed as suggestion #1 ("why <topic>"), sometimes with an "s"
  - outdated years: "g20 summit 2018" when it's 2026
  - drift: suggestions that share too few words with the topic
  - plural duplicates: "x tutorial" / "x tutorials" count as one phrase

Run:  python -m gap.demand "claude code" --lang de --country DE
"""
import argparse, csv, logging, re, string, time

from gap.http import get_youtube_autocomplete_suggestions

QUESTION_PREFIXES = {
    "en": ["", "how to ", "why ", "what is ", "best "],
    "de": ["", "wie ", "warum ", "was ist ", "beste "],
}
MIN_SEED_WORD_SHARE = 0.6   # a suggestion must contain at least 60% of the topic's words
YEAR = re.compile(r"\b(19[5-9]\d|20\d\d)\b")


def _norm(text):
    """Lowercase, single spaces, trailing plural 's' dropped per word: for comparing, not for display."""
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in text.lower().split())


def _shares_topic(phrase, seed_words):
    """True if the phrase contains enough of the topic's words (prefix match, so ruling ~ rulings)."""
    words = phrase.split()
    hits = sum(1 for sw in seed_words if any(w.startswith(sw[:5]) for w in words))
    return hits >= max(1, round(MIN_SEED_WORD_SHARE * len(seed_words)))


def _outdated(phrase, this_year):
    return any(int(y) < this_year - 1 for y in YEAR.findall(phrase))


def find_search_phrases(seed, lang="en", country="US", deep=False):
    """Returns {phrase: {"best_rank": 0-9, "hits": int, "plain": bool}} without echoes and noise."""
    seed = seed.strip().lower()
    seed_words = [w for w in seed.split() if len(w) > 2] or seed.split()
    letters = [""] + (list(string.ascii_lowercase) if deep else [])
    this_year = time.localtime().tm_year
    phrases, by_norm = {}, {}

    for prefix in QUESTION_PREFIXES.get(lang, QUESTION_PREFIXES["en"]):
        for letter in letters:
            query = f"{prefix}{seed} {letter}".strip()
            echoes = {_norm(query), _norm(f"{prefix}{seed}"), _norm(seed)}
            for rank, phrase in enumerate(get_youtube_autocomplete_suggestions(query, lang, country)):
                phrase = " ".join(phrase.lower().split())
                key = _norm(phrase)
                if key in echoes:                          # what we typed, handed back
                    continue
                if not _shares_topic(phrase, seed_words):  # drifted to another topic
                    continue
                if _outdated(phrase, this_year):           # "... 2018"
                    continue
                phrase = by_norm.setdefault(key, phrase)   # "tutorials" -> first seen "tutorial"
                entry = phrases.setdefault(phrase, {"best_rank": rank, "hits": 0, "plain": False})
                entry["best_rank"] = min(entry["best_rank"], rank)
                entry["hits"] += 1
                entry["plain"] = entry["plain"] or prefix == ""
    return phrases


def demand_order(entry):
    """Sort key, strongest demand first: suggested for the bare topic, then seen in more of our
    queries, then higher in the list. A readable order, not an invented score."""
    return (not entry["plain"], -entry["hits"], entry["best_rank"])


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
    rows.sort(key=demand_order)

    with open(args.out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["seed", "phrase", "best_rank", "hits", "plain"])
        writer.writeheader()
        writer.writerows(rows)

    print(f"{'rank':>4} {'hits':>4} {'plain':>5}  phrase")
    for r in rows[:20]:
        print(f"{r['best_rank']:>4} {r['hits']:>4} {'yes' if r['plain'] else '':>5}  {r['phrase']}")
    print(f"\n{len(rows)} phrases -> {args.out}")


if __name__ == "__main__":
    main()
