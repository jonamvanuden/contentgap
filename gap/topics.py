"""LLM topic labeler: turns raw Bluesky phrases into clean, categorized topics.

Counting finds what's FREQUENT; the LLM decides what's a TOPIC.
Per candidate phrase (with 2 example posts) the local LLM returns:
  keep           is this a specific subject someone could make a video about?
  topic          clean, searchable phrase (what you'd type into YouTube)
  category       fixed set, see CATEGORIES
  kind           news / event / evergreen / meme: how fast it goes stale
  audience_hint  who would watch a video about it (one short phrase)

Runs in batches so the prompt fits the model's context.

Provider + model from .env (see gap/llm.py): TOPICS_PROVIDER=deepinfra is fast and costs cents;
the default is local Ollama with the 7B (the 32B with a big context spilled out of 24 GB VRAM
onto the CPU, measured 14 Dec: 37 GB, 39% CPU -> minutes per batch).
"""
import logging

import requests

from gap.llm import chat_json, settings

log = logging.getLogger("gap")

CATEGORIES = ["tech_ai", "software_dev", "gaming", "science", "business_finance", "crypto",
              "politics", "news_world", "sports", "entertainment", "music", "art_design",
              "health_fitness", "food", "lifestyle", "education", "other"]
KINDS = ["news", "event", "evergreen", "meme"]
BATCH_SIZE = 25
NUM_CTX = 8192   # Ollama only: enough for a batch of 25 with examples; bigger = more VRAM

PROMPT = """Below are phrases that many people used on Bluesky in the last minutes, each with example posts.

For each phrase decide:
- keep: true only if it is a SPECIFIC subject someone could make a YouTube video about
  (a product, person, event, game, technique, release, controversy...).
  false for greetings, everyday chatter, generic words, link/website fragments, bot or weather-alert text.
- topic: the subject as a short YouTube search phrase, 1-5 words, lowercase (e.g. "gemini 3 release").
- category: one of {categories}
- kind: news (stale within days), event (tied to a date), evergreen (stays relevant), meme (internet joke/trend)
- audience_hint: who would watch a video about it, max 5 words

Phrases:
{items}

Answer as JSON: {{"items": [{{"id": <number>, "keep": ..., "topic": ..., "category": ..., "kind": ..., "audience_hint": ...}}, ...]}}
Include every id."""

SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "id": {"type": "integer"},
            "keep": {"type": "boolean"},
            "topic": {"type": "string"},
            "category": {"type": "string", "enum": CATEGORIES},
            "kind": {"type": "string", "enum": KINDS},
            "audience_hint": {"type": "string"},
        },
        "required": ["id", "keep", "topic", "category", "kind", "audience_hint"],
    }}},
    "required": ["items"],
}


def _label_batch(batch):
    """batch = [(id, phrase, [example texts])] -> {id: label dict}"""
    items = "\n".join(
        f'{i}. "{phrase}"\n' + "\n".join(f"   - {ex[:160]}" for ex in examples)
        for i, phrase, examples in batch
    )
    try:
        prompt = PROMPT.format(categories=", ".join(CATEGORIES), items=items)
        labels = chat_json("topics", prompt, SCHEMA, num_ctx=NUM_CTX)["items"]
    except (requests.RequestException, ValueError, KeyError, TypeError) as e:
        log.warning("topic labeling failed for a batch: %s", e)
        return {}
    return {lab["id"]: lab for lab in labels if isinstance(lab, dict) and "id" in lab}


def label_candidates(candidates):
    """candidates = [{"phrase", "people", "examples"}] -> same dicts plus LLM labels.

    Unlabeled candidates (LLM failed) get keep=None, so they're visible but not used as seeds.
    """
    numbered = list(enumerate(candidates, 1))
    log.info("labeling with %s / %s", *settings("topics"))
    for start in range(0, len(numbered), BATCH_SIZE):
        batch = numbered[start:start + BATCH_SIZE]
        log.info("labeling topics %s-%s of %s...", start + 1, start + len(batch), len(numbered))
        labels = _label_batch([(i, c["phrase"], c["examples"]) for i, c in batch])
        for i, c in batch:
            lab = labels.get(i, {})
            c["keep"] = lab.get("keep")
            c["topic"] = (lab.get("topic") or c["phrase"]).strip().lower()
            c["category"] = lab.get("category", "")
            c["kind"] = lab.get("kind", "")
            c["audience_hint"] = lab.get("audience_hint", "")
    return candidates


def merge_topics(candidates):
    """Several raw phrases can become the same topic ("gemini 3", "gemini 3 release").
    Merge them: keep the strongest, remember the raw phrases."""
    merged = {}
    for c in candidates:
        if not c.get("keep"):
            continue
        t = merged.get(c["topic"])
        if t is None:
            merged[c["topic"]] = {**c, "raw_phrases": [c["phrase"]]}
        else:
            t["raw_phrases"].append(c["phrase"])
            if c["people"] > t["people"]:
                for key in ("people", "examples", "category", "kind", "audience_hint"):
                    t[key] = c[key]
    return sorted(merged.values(), key=lambda t: t["people"], reverse=True)
