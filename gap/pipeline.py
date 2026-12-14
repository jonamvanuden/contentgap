"""Step 7 — Pipeline: seeds in, ranked gaps (and a course of action) out.

  seeds  ->  demand (autocomplete, free)  ->  top phrases  ->  classify (supply + relevance)  ->  gaps.csv
         ->  optional: advisor (--advise) -> course of action

Seeds come from the command line or a file (one per line, e.g. exported Bluesky burst phrases).

Run:  python -m gap.pipeline "claude code" "n8n"
      python -m gap.pipeline --seeds-file seeds.txt --per-seed 5 --max-phrases 20
      python -m gap.pipeline "gemini 3" --advise --progress-file live/pipeline.json   (used by the web dashboard)
      python -m gap.pipeline "claude code" --pick tail --deep      (long tail: weaker demand, fewer competitors)

Which suggestions per topic get checked (--pick), from the topic's list sorted strongest demand first:
  top     the strongest ones (most searched, but often already covered)
  spread  evenly from strongest to weakest (default: shows where the gaps sit)
  tail    the weakest ones (still real searches, usually less competition)
--deep also asks autocomplete for "topic a".."topic z": many more long-tail phrases, no quota, but ~3 min per topic.

Quota: each phrase costs ~100-200 units (one or two searches). --max-phrases caps the run.

Ranking (no invented score, just a sort order you can read):
  1. gap type:  short_missing > short_thin > content_gap > covered
  2. best long-form views (proof that people watch the topic), highest first
  3. autocomplete position (best_rank), lowest first
"""
import argparse, csv, json, logging, time, traceback
from pathlib import Path

import gap.http
from gap.classify import classify_phrase
from gap.demand import demand_order, find_search_phrases
from gap.live import write_state

log = logging.getLogger("gap")

GAP_ORDER = {"short_missing": 0, "short_thin": 1, "content_gap": 2, "covered": 3}


class Progress:
    """Writes the pipeline's progress to a JSON file (for the web dashboard). No file = no-op."""

    def __init__(self, path):
        self.path = Path(path) if path else None
        self.state = {"phase": "starting", "started_at": time.time(), "log": []}

    def update(self, **fields):
        self.state.update(fields, updated_at=time.time())
        if self.path:
            write_state(self.state, self.path)

    def say(self, message):
        log.info(message)
        self.state["log"] = (self.state["log"] + [message])[-40:]
        self.update()


def read_seeds(args):
    seeds = list(args.seeds)
    if args.seeds_file:
        lines = Path(args.seeds_file).read_text(encoding="utf-8").splitlines()
        seeds += [s.strip() for s in lines if s.strip() and not s.strip().startswith("#")]
    return list(dict.fromkeys(s.lower() for s in seeds))  # unique, keep order


PICKS = ("top", "spread", "tail")


def choose(ranked, n, pick):
    """n items from a list sorted strongest first: the top, evenly spread, or the tail."""
    if n >= len(ranked):
        return list(enumerate(ranked))
    if pick == "top":
        idx = range(n)
    elif pick == "tail":
        idx = range(len(ranked) - n, len(ranked))
    else:  # spread: first, last and evenly in between
        idx = sorted({round(i * (len(ranked) - 1) / max(n - 1, 1)) for i in range(n)})
    return [(i, ranked[i]) for i in idx]


def pick_phrases(seeds, lang, country, per_seed, max_phrases, progress=None, pick="spread", deep=False):
    """Autocomplete phrases per seed, chosen by `pick`. Free (no API quota).

    Returns (phrases, seeds_without_demand). Each phrase keeps its position in the seed's list (pos/of).
    """
    picked, no_demand = {}, []
    for seed in seeds:
        if progress and deep:
            progress.say(f"'{seed}': deep search for long-tail suggestions (takes a few minutes)...")
        found = find_search_phrases(seed, lang, country, deep=deep)
        if not found:
            no_demand.append(seed)
            if progress:
                progress.say(f"'{seed}': no YouTube searches yet (too early or no demand)")
            continue
        ranked = sorted(found.items(), key=lambda kv: demand_order(kv[1]))
        chosen = choose(ranked, per_seed, pick)
        for i, (phrase, entry) in chosen:
            picked.setdefault(phrase, {"seed": seed, **entry, "pos": i + 1, "of": len(ranked)})
        if progress:
            where = ", ".join(str(i + 1) for i, _ in chosen)
            progress.say(f"'{seed}': {len(found)} search suggestions, checking positions {where} ({pick})")
    phrases = list(picked.items())[:max_phrases]
    if len(picked) > max_phrases:
        log.info("capped at %s phrases (of %s) to protect quota", max_phrases, len(picked))
    return phrases, no_demand


def rank(rows):
    return sorted(rows, key=lambda r: (
        GAP_ORDER.get(r["gap_type"], 9),
        -(r["best_long_views"] or 0),
        r["best_rank"],
    ))


def run(seeds, lang="en", country="US", per_seed=5, max_phrases=20, progress=None, context=None, advise=False,
        pick="spread", deep=False):
    """The whole pipeline. Returns (ranked rows, seeds without demand, advice or None)."""
    progress = progress or Progress(None)
    progress.update(phase="demand", seeds=seeds, lang=lang, country=country, per_seed=per_seed, pick=pick, deep=deep)
    phrases, no_demand = pick_phrases(seeds, lang, country, per_seed, max_phrases, progress, pick, deep)

    queue = [{"phrase": p, "seed": d["seed"], "pos": d["pos"], "of": d["of"], "status": "pending"} for p, d in phrases]
    progress.update(phase="classifying", total=len(queue), done=0, queue=queue, no_demand=no_demand)
    progress.say(f"checking {len(queue)} search phrases on YouTube (max ~{len(queue) * 204} quota units)")

    rows = []
    for i, ((phrase, demand), item) in enumerate(zip(phrases, queue), 1):
        item["status"] = "running"
        progress.update(current=phrase)
        result = classify_phrase(phrase, lang, country)
        row = {"seed": demand["seed"], "best_rank": demand["best_rank"], "hits": demand["hits"],
               "pos": demand["pos"], "of": demand["of"], **result}
        rows.append(row)
        item.update(status="done", gap_type=result["gap_type"])
        progress.update(done=i)
        progress.say(f"[{i}/{len(queue)}] {phrase}: {result['gap_type']}")
    rows = rank(rows)
    progress.update(results=rows, current=None)

    advice = None
    if advise:
        from gap.advisor import advise as make_advice
        progress.update(phase="advising")
        progress.say("writing the course of action...")
        advice = make_advice(rows, no_demand, context or {})
        progress.update(advice=advice)
    return rows, no_demand, advice


def _fmt(n):
    return "-" if n is None else f"{n:,}"


def main():
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    logging.getLogger("gap").setLevel(logging.INFO)

    ap = argparse.ArgumentParser()
    ap.add_argument("seeds", nargs="*", help='seed topics, e.g. "claude code"')
    ap.add_argument("--seeds-file", help="file with one seed per line (# = comment)")
    ap.add_argument("--per-seed", type=int, default=5, help="top autocomplete phrases per seed")
    ap.add_argument("--max-phrases", type=int, default=20, help="hard cap per run (quota guard)")
    ap.add_argument("--pick", choices=PICKS, default="spread", help="which suggestions per topic: top, spread, tail")
    ap.add_argument("--deep", action="store_true", help="also try topic + a..z: more long tail, slower, no quota")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--country", default="US")
    ap.add_argument("--cache-hours", type=float, default=24, help="reuse cached answers this long")
    ap.add_argument("--advise", action="store_true", help="also write a course of action")
    ap.add_argument("--context-file", help="JSON {seed: {category, kind, people, ...}} from the Bluesky run")
    ap.add_argument("--progress-file", help="write live progress as JSON (web dashboard)")
    ap.add_argument("--out", default="gaps.csv")
    args = ap.parse_args()

    gap.http.CACHE_HOURS = args.cache_hours
    seeds = read_seeds(args)
    if not seeds:
        ap.error("give seeds or --seeds-file")
    context = {}
    if args.context_file and Path(args.context_file).exists():
        context = {k.lower(): v for k, v in json.loads(Path(args.context_file).read_text(encoding="utf-8")).items()}

    progress = Progress(args.progress_file)
    try:
        rows, no_demand, advice = run(seeds, args.lang, args.country, args.per_seed, args.max_phrases,
                                      progress, context, args.advise, args.pick, args.deep)
    except Exception as e:
        progress.update(phase="error", error=f"{type(e).__name__}: {e}", trace=traceback.format_exc()[-2000:])
        raise

    print(f"\n{'gap_type':<14} {'shorts':>6} {'1-3min':>6} {'long':>5} {'best long':>12} {'ac':>3}  phrase")
    for r in rows:
        print(f"{r['gap_type']:<14} {r['relevant_shorts']:>6} {r['relevant_shortish']:>6} "
              f"{_fmt(r['relevant_long']):>5} {_fmt(r['best_long_views']):>12} {r['best_rank']:>3}  {r['phrase']}")
    if no_demand:
        print(f"\nno YouTube searches yet (watch): {', '.join(no_demand)}")
    if advice:
        print(f"\n{advice['summary']}")
        for rec in advice["recommendations"]:
            print(f"  {rec['action']:<9} {rec['urgency']:<10} {rec['phrase']}")

    with open(args.out, "w", newline="", encoding="utf-8") as f:
        fields = ["phrase", "seed", "gap_type", "pos", "of", "relevant_shorts", "relevant_shortish", "relevant_long",
                  "best_short_views", "best_long_views", "best_rank", "hits", "units"]
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n{len(rows)} phrases -> {args.out}   (ac = autocomplete position, 0 = top)")
    progress.update(phase="done", finished_at=time.time())


if __name__ == "__main__":
    main()
