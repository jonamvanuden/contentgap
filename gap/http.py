"""Talking to YouTube: cached, throttled, never crashes."""
import hashlib, json, logging, random, time
from pathlib import Path

import requests

log = logging.getLogger("gap")

CACHE_DIR = Path(".cache")
MIN_DELAY_SECONDS = 1.0
CACHE_HOURS = 168  # default cache lifetime; the pipeline overrides it with --cache-hours
AUTOCOMPLETE_URL = "https://suggestqueries.google.com/complete/search"

_last_request_time = 0.0
_session = requests.Session()
_session.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0"


# ---------- public ----------

def get_youtube_autocomplete_suggestions(query, lang="en", country="US"):
    """What YouTube's search box suggests for `query`, most-searched first.

    Returns e.g. ["claude code tutorial", "claude code skills", ...]
    or [] if YouTube doesn't answer.
    """
    data = _fetch_json(AUTOCOMPLETE_URL, {
        "client": "firefox",   # clean JSON format
        "ds": "yt",            # YouTube, not Google web search
        "q": query,
        "hl": lang,            # language
        "gl": country,         # country / market
        "oe": "utf-8",         # keep umlauts intact
    }, default=[])
    return data[1] if len(data) > 1 else []


# ---------- plumbing ----------

def _wait_politely():
    global _last_request_time
    wait = MIN_DELAY_SECONDS + random.uniform(0, 0.5) - (time.time() - _last_request_time)
    if wait > 0:
        time.sleep(wait)
    _last_request_time = time.time()


def _fetch_json(url, params, default=None, cache_hours=None, retries=3):
    """GET + parse JSON. Cached on disk, retried with backoff, returns `default` on failure."""
    cache_hours = CACHE_HOURS if cache_hours is None else cache_hours
    key = hashlib.sha1(json.dumps([url, params], sort_keys=True).encode()).hexdigest()
    cache_file = CACHE_DIR / f"{key}.json"

    if cache_file.exists() and time.time() - cache_file.stat().st_mtime < cache_hours * 3600:
        return json.loads(cache_file.read_text(encoding="utf-8"))

    for attempt in range(1, retries + 1):
        try:
            _wait_politely()
            r = _session.get(url, params=params, timeout=15)
            if r.status_code == 429:
                raise requests.HTTPError("429 rate limited")
            r.raise_for_status()
            data = json.loads(r.content.decode("utf-8", errors="replace"))
        except (requests.RequestException, ValueError) as e:
            log.warning("request failed (%s/%s) %s: %s", attempt, retries, params.get("q"), e)
            if attempt < retries:
                time.sleep(2 ** attempt + random.uniform(0, 1))
            continue

        CACHE_DIR.mkdir(exist_ok=True)
        cache_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return data

    log.error("gave up on %s", params.get("q"))
    return default  # failures are never cached

# YouTube's EU cookie wall would otherwise redirect every request from Germany
_session.cookies.set("SOCS", "CAI", domain=".youtube.com")


def is_youtube_short(video_id):
    """True if the video is a Short, False if it's a normal video, None if unknown.

    Trick: youtube.com/shorts/<id> answers 200 for a Short,
    and redirects to /watch for a normal video.
    """
    try:
        _wait_politely()
        r = _session.head(f"https://www.youtube.com/shorts/{video_id}",
                          allow_redirects=False, timeout=10)
        return r.status_code == 200
    except requests.RequestException as e:
        log.warning("shorts check failed for %s: %s", video_id, e)
        return None