"""Course of action: which search phrases to turn into a Short, how urgently, and with what idea.

Split on purpose:
  - DECISIONS are rules you can read (action from gap type + views, urgency from the Bluesky "kind").
  - The LLM only WRITES: a short reason, a Short title + hook per phrase, and a summary.
  - Every number shown comes from the pipeline data; LLM answers for phrases we didn't give it are ignored.
If the LLM fails, you still get the rule-based plan, just without ideas.

Provider/model: ADVISOR_PROVIDER / ADVISOR_MODEL in .env (falls back to TOPICS_PROVIDER), see gap/llm.py.
"""
import json, logging

import requests

from gap.llm import chat_json

log = logging.getLogger("gap")

BIG_LONG_VIEWS = 100_000      # long videos with this many views = proven demand
ACTION_ORDER = {"make_now": 0, "consider": 1, "watch": 2, "skip": 3}
URGENCY = {"news": "today", "meme": "today", "event": "this_week", "evergreen": "anytime"}


def decide(row):
    """(action, rule text) for one pipeline row. Pure rules, no LLM."""
    gap_type, long_views = row["gap_type"], row.get("best_long_views") or 0
    if gap_type == "short_missing":
        return "make_now", "answered only by long videos, no Short exists"
    if gap_type == "short_thin":
        if long_views >= BIG_LONG_VIEWS:
            return "make_now", f"few short answers while long videos reach {long_views:,} views"
        return "consider", "a few short answers exist, room for a better one"
    if gap_type == "content_gap":
        return "consider", "people search it but nothing answers it yet (check it's a real question)"
    return "skip", "already covered by enough Shorts"


PROMPT = """You are a YouTube Shorts strategist. A gap analysis found these search phrases.
Each has a fixed ACTION already decided by rules; do not change it. For each phrase write:
- why: one sentence, plain language, using the numbers given (do not invent numbers)
- short_title: a punchy Shorts title (max 60 chars)
- hook: what is said in the first 2 seconds (max 15 words)

Then write a 2-3 sentence summary: which phrase to make first and why.

Search phrases (JSON):
{rows}

Answer as JSON:
{{"summary": "...", "items": [{{"phrase": "...", "why": "...", "short_title": "...", "hook": "..."}}]}}"""

SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "items": {"type": "array", "items": {
            "type": "object",
            "properties": {"phrase": {"type": "string"}, "why": {"type": "string"},
                           "short_title": {"type": "string"}, "hook": {"type": "string"}},
            "required": ["phrase", "why", "short_title", "hook"],
        }},
    },
    "required": ["summary", "items"],
}


def advise(rows, no_demand_seeds, context):
    """rows = ranked pipeline rows; context = {seed: {"kind", "category", "people", ...}} from Bluesky."""
    recs = []
    for r in rows:
        action, rule = decide(r)
        seed_ctx = context.get(r["seed"], {})
        recs.append({
            "phrase": r["phrase"],
            "seed": r["seed"],
            "action": action,
            "rule": rule,
            "urgency": URGENCY.get(seed_ctx.get("kind"), "anytime") if action != "skip" else "-",
            "gap_type": r["gap_type"],
            "evidence": {k: r.get(k) for k in ("relevant_shorts", "relevant_shortish", "relevant_long",
                                                 "best_short_views", "best_long_views", "best_rank", "hits",
                                                 "pos", "of")},
            "category": seed_ctx.get("category", ""),
            "bluesky_people": seed_ctx.get("people"),
            "why": rule,
            "short_title": "",
            "hook": "",
        })
    recs.sort(key=lambda x: (ACTION_ORDER[x["action"]], ["today", "this_week", "anytime", "-"].index(x["urgency"])))

    watch = [{"seed": s, "action": "watch", "urgency": "recheck daily",
              "why": "talked about on Bluesky but nobody searches it on YouTube yet: early buzz",
              "bluesky_people": context.get(s, {}).get("people"), "category": context.get(s, {}).get("category", "")}
             for s in no_demand_seeds]

    summary = _rule_summary(recs, watch)
    worth_writing = [x for x in recs if x["action"] != "skip"]
    if worth_writing:
        try:
            llm = chat_json("advisor", PROMPT.format(rows=json.dumps([{
                "phrase": x["phrase"], "action": x["action"], "urgency": x["urgency"],
                "gap_type": x["gap_type"], "rule": x["rule"], **x["evidence"],
                "bluesky_people": x["bluesky_people"], "category": x["category"],
            } for x in worth_writing], ensure_ascii=False)), SCHEMA, num_ctx=8192)
            by_phrase = {i["phrase"].strip().lower(): i for i in llm.get("items", []) if isinstance(i, dict) and "phrase" in i}
            for x in worth_writing:
                item = by_phrase.get(x["phrase"].lower())
                if item:  # only phrases we actually gave it
                    x["why"] = item.get("why") or x["why"]
                    x["short_title"] = item.get("short_title", "")
                    x["hook"] = item.get("hook", "")
            summary = llm.get("summary") or summary
        except (requests.RequestException, ValueError, KeyError, TypeError) as e:
            log.warning("advisor LLM failed, using the rule-based plan only: %s", e)

    return {"summary": summary, "recommendations": recs, "watch": watch}


def _rule_summary(recs, watch):
    make = [x["phrase"] for x in recs if x["action"] == "make_now"]
    if make:
        return f"Make first: '{make[0]}'." + (f" Also strong: {', '.join(make[1:3])}." if len(make) > 1 else "")
    consider = [x["phrase"] for x in recs if x["action"] == "consider"]
    if consider:
        return f"No clear winner; best option: '{consider[0]}'."
    if watch:
        return "Nothing to make right now; the topics are not searched on YouTube yet. Recheck tomorrow."
    return "Everything checked is already covered by Shorts. Try other topics."
