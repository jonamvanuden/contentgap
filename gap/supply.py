"""Step 3 — Supply: which videos already exist for a search phrase (YouTube Data API v3).

Run one phrase:        python -m gap.supply "claude code tutorial"
Only under 4 min:      python -m gap.supply "claude code tutorial" --short
Run from demand.csv:   python -m gap.supply --from demand.csv --top 10 --short

Quota per phrase: search = 100 units, video details = 1 unit, channel subscribers = 1 unit.
10,000 units/day free. Cached results cost nothing.
"""
import argparse, csv, logging, os, re

from dotenv import load_dotenv

from gap.http import _fetch_json

load_dotenv()
log = logging.getLogger("gap")

API = "https://www.googleapis.com/youtube/v3"
API_KEY = os.environ.get("YOUTUBE_API_KEY")


# ---------- YouTube API calls ----------

def search_video_ids(phrase, max_results=20, under_4_min=False, lang="en", country="US"):
    """IDs of the top search results, in YouTube's order. Costs 100 units."""
    params = {
        "part": "id",
        "q": phrase,
        "type": "video",
        "maxResults": min(max_results, 50),
        "relevanceLanguage": lang,
        "regionCode": country,
        "key": API_KEY,
    }
    if under_4_min:
        params["videoDuration"] = "short"  # YouTube's own "under 4 minutes" filter
    data = _fetch_json(f"{API}/search", params, default={})
    return [item["id"]["videoId"] for item in data.get("items", [])]


def get_video_details(video_ids):
    """Title, channel, date, duration, views for up to 50 videos. Costs 1 unit."""
    if not video_ids:
        return {}
    data = _fetch_json(f"{API}/videos", {
        "part": "snippet,contentDetails,statistics",
        "id": ",".join(video_ids[:50]),
        "key": API_KEY,
    }, default={})
    return {item["id"]: item for item in data.get("items", [])}


def get_channel_subscribers(channel_ids):
    """{channel_id: subscriber_count} for up to 50 channels. Costs 1 unit."""
    ids = list(dict.fromkeys(channel_ids))[:50]  # unique, keep order
    if not ids:
        return {}
    data = _fetch_json(f"{API}/channels", {
        "part": "statistics",
        "id": ",".join(ids),
        "key": API_KEY,
    }, default={})
    subs = {}
    for item in data.get("items", []):
        count = item["statistics"].get("subscriberCount")  # hidden on some channels
        subs[item["id"]] = int(count) if count is not None else None
    return subs


# ---------- helpers ----------

def iso_duration_to_seconds(text):
    """'PT1H2M5S' -> 3725. YouTube returns durations in this ISO 8601 format."""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", text or "")
    if not m:
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def video_format(seconds):
    """The API has no 'is Short' flag, so we go by length.

    short     <= 60s   almost always a Short
    short-ish <= 180s  could be a Short (max 3 min) or a short normal video
    long      >  180s  never a Short
    """
    if seconds is None:
        return "?"
    if seconds <= 60:
        return "short"
    if seconds <= 180:
        return "short-ish"
    return "long"


# ---------- main logic ----------

def get_supply(phrase, max_results=20, under_4_min=False, lang="en", country="US"):
    """Top videos for `phrase`, with details and channel size, in search order."""
    ids = search_video_ids(phrase, max_results, under_4_min, lang, country)
    details = get_video_details(ids)

    videos = []
    for position, vid in enumerate(ids):
        d = details.get(vid)
        if not d:
            continue  # deleted/private between search and details
        seconds = iso_duration_to_seconds(d["contentDetails"].get("duration"))
        views = d.get("statistics", {}).get("viewCount")
        videos.append({
            "position": position,
            "video_id": vid,
            "title": d["snippet"]["title"],
            "channel": d["snippet"]["channelTitle"],
            "channel_id": d["snippet"]["channelId"],
            "published": d["snippet"]["publishedAt"][:10],
            "duration_s": seconds,
            "views": int(views) if views is not None else None,
            "format": video_format(seconds),
            "url": f"https://www.youtube.com/watch?v={vid}",
        })

    subs = get_channel_subscribers([v["channel_id"] for v in videos])
    for v in videos:
        v["subscribers"] = subs.get(v["channel_id"])
    return videos


def print_videos(phrase, videos, under_4_min):
    label = " (under 4 min)" if under_4_min else ""
    shorts = sum(1 for v in videos if v["format"] == "short")
    print(f"\n=== {phrase}{label}: {shorts}/{len(videos)} short ===")
    print(f"{'#':>2} {'format':<9} {'views':>11} {'subs':>10} {'dur':>6} {'published':<10}  {'channel':<20} title")
    for v in videos:
        views = f"{v['views']:,}" if v["views"] is not None else "-"
        subs = f"{v['subscribers']:,}" if v.get("subscribers") is not None else "-"
        dur = f"{v['duration_s']}s" if v["duration_s"] is not None else "-"
        print(f"{v['position']:>2} {v['format']:<9} {views:>11} {subs:>10} {dur:>6} {v['published']:<10}  "
              f"{v['channel'][:20]:<20} {v['title'][:45]}")


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if not API_KEY:
        raise SystemExit("YOUTUBE_API_KEY missing: put it in .env")

    ap = argparse.ArgumentParser()
    ap.add_argument("phrase", nargs="?", help="single phrase to check")
    ap.add_argument("--from", dest="demand_csv", help="read phrases from demand.csv")
    ap.add_argument("--top", type=int, default=10, help="how many phrases from demand.csv")
    ap.add_argument("--results", type=int, default=20, help="videos per phrase (max 50)")
    ap.add_argument("--short", action="store_true", help="only videos under 4 minutes")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--country", default="US")
    ap.add_argument("--out", default="supply.csv")
    args = ap.parse_args()

    if args.phrase:
        phrases = [args.phrase]
    elif args.demand_csv:
        with open(args.demand_csv, encoding="utf-8") as f:
            phrases = [row["phrase"] for row in csv.DictReader(f)][: args.top]
    else:
        ap.error("give a phrase or --from demand.csv")

    rows = []
    for phrase in phrases:
        videos = get_supply(phrase, args.results, args.short, args.lang, args.country)
        print_videos(phrase, videos, args.short)
        rows += [{"phrase": phrase, "under_4_min": args.short, **v} for v in videos]

    with open(args.out, "w", newline="", encoding="utf-8") as f:
        fields = ["phrase", "under_4_min", "position", "video_id", "title", "channel", "channel_id",
                  "subscribers", "published", "duration_s", "views", "format", "url"]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n{len(rows)} videos for {len(phrases)} phrases -> {args.out}")


if __name__ == "__main__":
    main()