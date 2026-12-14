"""Live stats while listening to Bluesky.

Every few seconds LiveView.update() computes one snapshot:
  - totals: posts, posts/second, authors, phrases, time left
  - TOP: most-used phrases right now, with +people in the last 30s and rank movement
  - RISING: phrases that gained the most people in the last 30s
and then
  - writes it to live/state.json (always; the web dashboard in web/ reads this file)
  - draws it in the console when MODE=dev (needs: pip install rich)

Counts here are raw (bots not filtered yet) — the final list after listening is the clean one.
"""
import json, os, time
from collections import deque
from pathlib import Path

WINDOW_SECONDS = 30      # compare with the state this long ago
TOP_ROWS = 60            # phrases sent to the dashboard (console shows 20)
CONSOLE_ROWS = 20
RISING_ROWS = 12
SNAPSHOT_SIZE = 300      # phrases kept per snapshot (memory)
RATE_HISTORY = 150       # posts/s points kept for the sparkline
STATE_FILE = Path("live") / "state.json"


def write_state(state, path=STATE_FILE):
    """Write atomically (temp file + rename) so the web server never reads half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    for _ in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # Windows: reader has the file open for a moment
            time.sleep(0.05)


class LiveView:
    def __init__(self, seconds, lang, console=False):
        self.seconds = seconds
        self.lang = lang
        self.start = time.time()
        self.snapshots = deque()  # (time, {phrase: people}, {phrase: rank})
        self.rate_history = deque(maxlen=RATE_HISTORY)
        self._last = (self.start, 0)
        self.state = {}
        self.console = None
        if console:
            from rich.live import Live  # only needed for the console view
            self.console = Live(refresh_per_second=4, transient=False)

    def __enter__(self):
        if self.console:
            self.console.__enter__()
        return self

    def __exit__(self, *exc):
        if self.console:
            return self.console.__exit__(*exc)

    def update(self, authors, n_posts, n_authors):
        now = time.time()
        counts = {p: len(a) for p, a in authors.items() if len(a) >= 2}
        top = _collapse_fragments(sorted(counts, key=counts.get, reverse=True)[:SNAPSHOT_SIZE], counts)
        ranks = {p: i for i, p in enumerate(top, 1)}

        # the snapshot from ~30s ago to compare with
        while len(self.snapshots) > 1 and now - self.snapshots[1][0] >= WINDOW_SECONDS:
            self.snapshots.popleft()
        _, old_counts, old_ranks = self.snapshots[0] if self.snapshots else (now, {}, {})
        self.snapshots.append((now, {p: counts[p] for p in top}, ranks))

        last_t, last_posts = self._last
        if last_posts:  # skip the first sample: it includes connecting time
            self.rate_history.append(round((n_posts - last_posts) / max(now - last_t, 0.001), 1))
        self._last = (now, n_posts)

        elapsed = now - self.start
        rising = sorted(top, key=lambda p: counts[p] - old_counts.get(p, 0), reverse=True)
        self.state = {
            "phase": "listening",
            "lang": self.lang,
            "seconds": self.seconds,
            "elapsed": round(elapsed, 1),
            "left": round(max(self.seconds - elapsed, 0), 1),
            "posts": n_posts,
            "posts_per_sec": round(n_posts / max(elapsed, 1), 1),
            "authors": n_authors,
            "phrases": len(counts),
            "rate_history": list(self.rate_history),
            "window_seconds": WINDOW_SECONDS,
            "top": [{
                "phrase": p,
                "rank": ranks[p],
                "people": counts[p],
                "gained": counts[p] - old_counts.get(p, 0),
                "move": "new" if p not in old_ranks else old_ranks[p] - ranks[p],
            } for p in top[:TOP_ROWS]],
            "rising": [{"phrase": p, "people": counts[p], "gained": counts[p] - old_counts.get(p, 0)}
                       for p in rising[:RISING_ROWS] if counts[p] - old_counts.get(p, 0) > 0],
            "updated_at": now,
        }
        write_state(self.state)
        if self.console:
            self.console.update(_render(self.state))


def _collapse_fragments(phrases, counts):
    """Drop "taylor swift" when "taylor swift tour" has >= 80% of its people (same rule as the final list)."""
    return [
        p for p in phrases
        if not any(p != q and f" {p} " in f" {q} " and counts[q] >= 0.8 * counts[p] for q in phrases)
    ]


def _render(s):
    from rich.console import Group
    from rich.table import Table
    from rich.text import Text

    header = Text.assemble(
        ("BLUESKY LIVE ", "bold cyan"),
        f"lang={s['lang']}  posts {s['posts']:,}  ({s['posts_per_sec']:.0f}/s)  "
        f"authors {s['authors']:,}  phrases {s['phrases']:,}  ",
        (f"{s['left']:.0f}s left", "bold"),
    )
    w = s["window_seconds"]
    table = Table(title="TOP right now", title_justify="left", expand=False)
    for col, just in (("#", "right"), ("move", "center"), ("people", "right"), (f"+{w}s", "right"), ("phrase", "left")):
        table.add_column(col, justify=just)
    for row in s["top"][:CONSOLE_ROWS]:
        table.add_row(str(row["rank"]), _move(row["move"]), str(row["people"]),
                      Text(f"+{row['gained']}", style="green" if row["gained"] else "dim"), row["phrase"])

    rise = Table(title=f"RISING (most new people in {w}s)", title_justify="left", expand=False)
    rise.add_column(f"+{w}s", justify="right", style="green")
    rise.add_column("people", justify="right")
    rise.add_column("phrase")
    for row in s["rising"][:8]:
        rise.add_row(f"+{row['gained']}", str(row["people"]), row["phrase"])
    return Group(header, table, rise)


def _move(move):
    from rich.text import Text
    if move == "new":
        return Text("NEW", style="bold yellow")
    if move > 0:
        return Text(f"▲{move}", style="green")
    if move < 0:
        return Text(f"▼{-move}", style="red")
    return Text("·", style="dim")
