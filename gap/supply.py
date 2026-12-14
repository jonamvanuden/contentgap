"""Step 3 — Supply: which videos already exist for a search phrase.

Run one phrase:   python -m gap.supply "claude code tutorial"
Run from demand:  python -m gap.supply --from demand.csv --top 10
"""
import argparse, csv, hashlib, json, logging, random, time
from pathlib import Path

import yt_dlp

from urllib.parse import quote_plus

UNDER_4_MIN_FILTER = "EgIYAQ%3D%3D"   # YouTube's "Duration: Under 4 minutes" filter

from gap.http import is_youtube_short

log = logging.getLogger("gap")
CACHE_DIR = Path(".cache")
SHORTS_CACHE_FILE = CACHE_DIR / "is_short.json"
MAX_SHORT_SECONDS = 180  # Shorts can be up to 3 min; anything longer is long-form for sure


def search_youtube(phrase, max_results=20, retries=2):
    """Top YouTube search results for `phrase`. Returns [] if yt-dlp breaks."""
    key = hashlib.sha1(f"search|{phrase}|{max_results}".encode()).hexdigest()
    cache_file = CACHE_DIR / f"{key}.json"
    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    options = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True}
    for attempt in range(1, retries + 1):
        try:
            time.sleep(1 + random.uniform(0, 0.5))
            with yt_dlp.YoutubeDL(options) as ydl:
                result = ydl.extract_info(f"ytsearch{max_results}:{phrase}", download=False)
        except Exception as e:  # yt-dlp raises all kinds of things when YouTube changes
            log.warning("yt-dlp failed (%s/%s) for %r: %s", attempt, retries, phrase, e)
            time.sleep(2 ** attempt)
            continue

        videos = []
        for position, e in enumerate(result.get("entries") or []):
            if not e or not e.get("id"):
                continue
            videos.append({
                "position": position,
                "video_id": e["id"],
                "title": e.get("title") or "",
                "channel": e.get("channel") or e.get("uploader") or "",
                "duration_s": e.get("duration"),
                "views": e.get("view_count"),
                "url": e.get("url") or "",
            })
        CACHE_DIR.mkdir(exist_ok=True)
        cache_file.write_text(json.dumps(videos, ensure_ascii=False), encoding="utf-8")
        return videos

    log.error("yt-dlp gave up on %r. If this keeps happening: pip install -U yt-dlp", phrase)
    return []


def _load_shorts_cache():
    if SHORTS_CACHE_FILE.exists():
        return json.loads(SHORTS_CACHE_FILE.read_text(encoding="utf-8"))
    return {}


def mark_shorts(videos):
    """Adds "is_short" to each video. Only asks YouTube when it can't tell from the data."""
    cache = _load_shorts_cache()
    for v in videos:
        if "/shorts/" in v["url"]:
            v["is_short"] = True
        elif v["duration_s"] and v["duration_s"] > MAX_SHORT_SECONDS:
            v["is_short"] = False
        elif v["video_id"] in cache:
            v["is_short"] = cache[v["video_id"]]
        else:
            v["is_short"] = is_youtube_short(v["video_id"])
            if v["is_short"] is not None:
                cache[v["video_id"]] = v["is_short"]
    CACHE_DIR.mkdir(exist_ok=True)
    SHORTS_CACHE_FILE.write_text(json.dumps(cache), encoding="utf-8")
    return videos


def get_supply(phrase, max_results=20):
    return mark_shorts(search_youtube(phrase, max_results))


def print_videos(phrase, videos):
    print(f"\n=== {phrase} ===")
    print(f"{'#':>2} {'type':<5} {'views':>10} {'dur':>6}  title")
    for v in videos:
        kind = {True: "SHORT", False: "long", None: "?"}[v["is_short"]]
        views = f"{v['views']:,}" if v["views"] is not None else "-"
        dur = f"{v['duration_s']:.0f}s" if v["duration_s"] else "-"
        print(f"{v['position']:>2} {kind:<5} {views:>10} {dur:>6}  {v['title'][:60]}")


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("phrase", nargs="?", help="single phrase to check")
    ap.add_argument("--from", dest="demand_csv", help="read phrases from demand.csv")
    ap.add_argument("--top", type=int, default=10, help="how many phrases from demand.csv")
    ap.add_argument("--results", type=int, default=20, help="videos per phrase")
    ap.add_argument("--out", default="supply.csv")
    args = ap.parse_args()

    if args.phrase:
        phrases = [args.phrase]
    elif args.demand_csv:
        with open(args.demand_csv, encoding="utf-8") as f:
            phrases = [row["phrase"] for row in csv.DictReader(f)][: args.top]
    else:
        ap.error('give a phrase or --from demand.csv')

    rows = []
    for phrase in phrases:
        videos = get_supply(phrase, args.results)
        print_videos(phrase, videos)
        rows += [{"phrase": phrase, **v} for v in videos]

    with open(args.out, "w", newline="", encoding="utf-8") as f:
        fields = ["phrase", "position", "video_id", "title", "channel", "duration_s", "views", "is_short", "url"]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n{len(rows)} videos for {len(phrases)} phrases -> {args.out}")


if __name__ == "__main__":
    main()