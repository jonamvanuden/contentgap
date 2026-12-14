"""Step 0 — Seeds from Bluesky: what are people talking about right now?

1. Listen to Bluesky Jetstream (public live feed, no login) for N seconds.
2. Count 2-3 word phrases + hashtags by DISTINCT authors (a bot posting 500x counts once).
   Cheap filters: links/domains stripped, likely bots (> MAX_POSTS_PER_AUTHOR posts) ignored.
3. Local LLM (gap/topics.py) turns the top candidates into clean topics with
   category, kind (news/event/evergreen/meme) and audience, and drops chatter.

Output:
  topics.csv   top 100 topics with all details
  seeds.txt    top --seeds topics, ready for: python -m gap.pipeline --seeds-file seeds.txt

Live stats go to live/state.json (the web dashboard in web/ shows them).
Console view: put MODE=dev in .env for a live console table too. Needs: pip install rich

Run:  python -m gap.bluesky                          # 5 min, English
      python -m gap.bluesky --seconds 60 --no-llm    # quick test without LLM
      python -m gap.bluesky --lang de --seeds 30

Note: one window shows what's POPULAR now, not what's RISING (that needs earlier windows to compare).
"""
import argparse, csv, json, logging, os, re, time
from collections import Counter, defaultdict
from pathlib import Path

from dotenv import load_dotenv
from websockets.sync.client import connect

from gap.live import LiveView, write_state

RUNS_DIR = Path("live") / "runs"
from gap.topics import label_candidates, merge_topics

load_dotenv()
log = logging.getLogger("gap")

DEV_MODE = os.environ.get("MODE", "").lower() == "dev"   # .env: MODE=dev -> live console view
LIVE_REFRESH_SECONDS = 2

JETSTREAM = "wss://jetstream2.us-east.bsky.network/subscribe?wantedCollections=app.bsky.feed.post"
MAX_POSTS_PER_AUTHOR = 3     # more posts than this in one window = probably a bot, ignored
MIN_AUTHORS = 3              # a phrase needs at least this many different people
CANDIDATES_FOR_LLM = 250     # top raw phrases the LLM looks at
EXAMPLES_PER_PHRASE = 2

STOPWORDS = set("""
a about above after again against all also am an and any are aren't as at be because been before being
below between both but by can can't cannot could couldn't did didn't do does doesn't doing don't down during
each even ever every few for from further get gets getting go goes going gonna got had hadn't has hasn't have
haven't having he he'd he'll he's her here here's hers herself him himself his how how's i i'd i'll i'm i've
if in into is isn't it it's its itself just know last least less let let's like lol make many may me might
more most much must mustn't my myself need never new no nor not now of off oh ok okay on once one only or
other ought our ours ourselves out over own people please pretty really right said same say says see she
she'd she'll she's should shouldn't so some still such sure take than thank thanks that that's the their
theirs them themselves then there there's these they they'd they'll they're they've thing things think this
those though through time to today too under until up us very want was wasn't way we we'd we'll we're we've
well were weren't what what's when when's where where's which while who who's whom why why's will with
won't would wouldn't yeah yes yet you you'd you'll you're you've your yours yourself yourselves
also back day good great love lot much year years first two even next little big best
aber als am an auch auf aus bei bin bis bist da damit dann das dass dem den der des die dies doch du durch
ein eine einem einen einer es für hab habe hat hatte ich ihr im in ist ja jetzt kann kein man mein mit
nach nicht noch nur oder schon sehr sein sich sie sind so über um und uns von vor war was weil wenn wie
wir wird zu zum zur
""".split())

URL = re.compile(r"https?://\S+|www\.\S+")
DOMAIN = re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|app|io|social|co|de|uk|tv|ly|be|gg|me|ai|dev|xyz|news|link|blog)\b\S*")
MENTION = re.compile(r"@[\w.-]+")
WORD = re.compile(r"[#\w][\w'+-]*\w|[#\w]")


def tokens(text):
    text = text.lower()
    text = MENTION.sub(" ", DOMAIN.sub(" ", URL.sub(" ", text)))
    return WORD.findall(text)


def phrases_in(text):
    """Hashtags + 2-3 word phrases that don't start or end with a stopword."""
    toks = tokens(text)
    found = {t for t in toks if t.startswith("#") and len(t) > 2}
    words = [t for t in toks if not t.startswith("#")]
    for n in (2, 3):
        for i in range(len(words) - n + 1):
            gram = words[i:i + n]
            if gram[0] in STOPWORDS or gram[-1] in STOPWORDS:
                continue
            # numbers are fine inside ("gemini 3", "gta 6"), not as the start or the whole phrase
            if gram[0].isdigit() or all(w.isdigit() for w in gram) or any(len(w) < 2 and not w.isdigit() for w in gram):
                continue
            found.add(" ".join(gram))
    return found


def listen(seconds=300, lang="en", live=False):
    """Collect posts. Returns (authors per phrase, example post ids per phrase, texts, posts per author).

    live=True shows a refreshing console view (gap/live.py) instead of a progress line every 30s.
    """
    authors = defaultdict(set)
    examples = defaultdict(list)
    texts = []
    posts_per_author = Counter()
    deadline = time.time() + seconds

    # stats are always written to live/state.json (web dashboard); console table only when live=True
    view = LiveView(seconds, lang, console=live)
    with view:
        _collect(deadline, lang, authors, examples, texts, posts_per_author, view)
    return authors, examples, texts, posts_per_author, view.state


def _collect(deadline, lang, authors, examples, texts, posts_per_author, view):
    last_report = time.time()
    while time.time() < deadline:
        try:
            with connect(JETSTREAM, open_timeout=15, close_timeout=2) as ws:
                while time.time() < deadline:
                    msg = json.loads(ws.recv(timeout=30))
                    commit = msg.get("commit") or {}
                    if msg.get("kind") != "commit" or commit.get("operation") != "create":
                        continue
                    record = commit.get("record") or {}
                    if lang not in (record.get("langs") or []):
                        continue
                    text = record.get("text", "")
                    did = msg["did"]
                    posts_per_author[did] += 1
                    post_id = len(texts)
                    texts.append(text)
                    for phrase in phrases_in(text):
                        authors[phrase].add(did)
                        if len(examples[phrase]) < EXAMPLES_PER_PHRASE:
                            examples[phrase].append(post_id)
                    if time.time() - last_report > LIVE_REFRESH_SECONDS:
                        view.update(authors, len(texts), len(posts_per_author))
                        if not view.console and int(view.state["elapsed"]) % 30 < LIVE_REFRESH_SECONDS:
                            log.info("%s posts so far, %ss left", len(texts), int(view.state["left"]))
                        last_report = time.time()
        except Exception as e:  # dropped connection, timeout: reconnect and keep listening
            log.warning("connection problem (%s), reconnecting", e)
            time.sleep(2)


def top_phrases(authors, posts_per_author, top, min_authors=MIN_AUTHORS):
    """[(phrase, people)] by distinct non-bot authors, without fragment duplicates.

    A phrase is dropped when a longer phrase containing it is used by almost the same people:
    "code skills" goes if "claude code skills" has >= 80% of its authors.
    """
    bots = {did for did, n in posts_per_author.items() if n > MAX_POSTS_PER_AUTHOR}
    counts = {}
    for phrase, dids in authors.items():
        n = len(dids - bots)
        if n >= min_authors:
            counts[phrase] = n
    keep = [
        p for p, c in counts.items()
        if not any(p != q and f" {p} " in f" {q} " and cq >= 0.8 * c for q, cq in counts.items())
    ]
    keep.sort(key=lambda p: counts[p], reverse=True)
    return [(p, counts[p]) for p in keep[:top]], len(bots)


def main():
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    logging.getLogger("gap").setLevel(logging.INFO)
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=300)
    ap.add_argument("--lang", default="en")
    ap.add_argument("--top", type=int, default=100, help="topics in topics.csv")
    ap.add_argument("--seeds", type=int, default=20, help="topics written to seeds.txt")
    ap.add_argument("--no-llm", action="store_true", help="raw phrases only, no labeling")
    ap.add_argument("--out", default="topics.csv")
    ap.add_argument("--seeds-out", default="seeds.txt")
    args = ap.parse_args()

    log.info("listening to Bluesky for %ss (lang=%s)%s...", args.seconds, args.lang,
             ", live view (MODE=dev)" if DEV_MODE else "")
    authors, examples, texts, posts_per_author, state = listen(args.seconds, args.lang, live=DEV_MODE)

    n_candidates = args.top if args.no_llm else CANDIDATES_FOR_LLM
    ranked, n_bots = top_phrases(authors, posts_per_author, n_candidates)
    log.info("%s posts from %s authors (%s likely bots ignored), %s candidate phrases",
             len(texts), len(posts_per_author), n_bots, len(ranked))

    candidates = [{
        "phrase": p,
        "people": people,
        "examples": [texts[i].replace("\n", " ") for i in examples[p]],
    } for p, people in ranked]

    state.update(phase="labeling", bots=n_bots, candidates=len(ranked), left=0)
    write_state(state)

    if args.no_llm:
        topics = [{**c, "topic": c["phrase"], "keep": True, "category": "", "kind": "",
                   "audience_hint": "", "raw_phrases": [c["phrase"]]} for c in candidates]
    else:
        topics = merge_topics(label_candidates(candidates))
        dropped = sum(1 for c in candidates if c.get("keep") is False)
        log.info("LLM kept %s topics, dropped %s phrases as chatter/noise", len(topics), dropped)
    topics = topics[: args.top]

    run_id = time.strftime("%Y%m%d-%H%M%S")
    state.update(phase="done", finished_at=time.time(), run_id=run_id, topics=[{
        "topic": t["topic"], "people": t["people"], "category": t["category"], "kind": t["kind"],
        "audience_hint": t["audience_hint"], "example": t["examples"][0][:200] if t["examples"] else "",
    } for t in topics])
    write_state(state)
    write_state(state, RUNS_DIR / f"{run_id}.json")  # history: the dashboard can reload old runs

    print(f"\nTop {len(topics)} topics ({len(texts)} posts, {args.seconds}s, lang={args.lang}):\n")
    print(f"{'#':>3} {'people':>6}  {'category':<16} {'kind':<9}  topic")
    for i, t in enumerate(topics, 1):
        print(f"{i:>3} {t['people']:>6}  {t['category']:<16} {t['kind']:<9}  {t['topic']}")

    with open(args.out, "w", newline="", encoding="utf-8") as f:
        fields = ["rank", "topic", "people", "category", "kind", "audience_hint", "raw_phrases", "example"]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for i, t in enumerate(topics, 1):
            writer.writerow({
                "rank": i, "topic": t["topic"], "people": t["people"], "category": t["category"],
                "kind": t["kind"], "audience_hint": t["audience_hint"],
                "raw_phrases": " | ".join(t["raw_phrases"]),
                "example": t["examples"][0][:200] if t["examples"] else "",
            })

    with open(args.seeds_out, "w", encoding="utf-8") as f:
        f.write(f"# Bluesky top {args.seeds} topics, {args.seconds}s, lang={args.lang}, {time.strftime('%Y-%m-%d %H:%M')}\n")
        f.write("\n".join(t["topic"].lstrip("#") for t in topics[: args.seeds]) + "\n")

    print(f"\n-> {args.out} (all details)   -> {args.seeds_out} (top {args.seeds} as seeds)")
    print(f"next: python -m gap.pipeline --seeds-file {args.seeds_out} --per-seed 2")


if __name__ == "__main__":
    main()
