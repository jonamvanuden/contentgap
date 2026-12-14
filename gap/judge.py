"""LLM judge: does a video title actually answer a search phrase?

The embedding model knows the topic but not the intent ("is this a tutorial?").
This asks an LLM — local Ollama (free) or DeepInfra (cheap, fast), see gap/llm.py.

Config in .env (optional):
  JUDGE_PROVIDER=ollama                     # or: deepinfra
  JUDGE_MODEL=qwen-coder-32b-pro:latest     (qwen2.5vl:latest = faster but more lenient)

Test:  python -m gap.judge "claude code tutorial" "Claude Code Explained in 60 Seconds" "24/7 Live stream"
"""
import logging, sys

import requests

from gap.llm import chat_json, settings

log = logging.getLogger("gap")

PROMPT = """A viewer searched YouTube for: "{phrase}"

For each video title below, decide: would watching this video give the viewer what they searched for?
- true  = it covers the searched subject itself. Short formats count: a 60-second explainer,
          quick how-to or overview of the searched subject is a valid answer.
- false = it is about a narrower sub-topic or a different feature, a different angle,
          a livestream, only loosely related, or off-topic

Titles:
{titles}

Answer with JSON: {{"answers": [true/false for each title, in the same order]}}"""


def judge_titles(phrase, titles):
    """[True/False per title]. Returns [None, ...] if the LLM fails, so callers can fall back."""
    if not titles:
        return []
    numbered = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(titles))
    schema = {
        "type": "object",
        "properties": {"answers": {"type": "array", "items": {"type": "boolean"}}},
        "required": ["answers"],
    }
    try:
        # small context keeps the 32B fully on the GPU (bigger context spilled to CPU)
        answers = chat_json("judge", PROMPT.format(phrase=phrase, titles=numbered), schema,
                            num_ctx=4096, timeout=120)["answers"]
    except (requests.RequestException, ValueError, KeyError, TypeError) as e:
        log.warning("judge failed for %r: %s", phrase, e)
        return [None] * len(titles)

    if len(answers) != len(titles):
        log.warning("judge returned %s answers for %s titles", len(answers), len(titles))
        return [None] * len(titles)
    return [bool(a) for a in answers]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if len(sys.argv) < 3:
        raise SystemExit('usage: python -m gap.judge "phrase" "title 1" "title 2" ...')
    phrase, titles = sys.argv[1], sys.argv[2:]
    print("judge: %s / %s" % settings("judge"))
    for title, ok in zip(titles, judge_titles(phrase, titles)):
        print(f"{ {True: 'YES', False: ' - ', None: ' ? '}[ok] }  {title}")
