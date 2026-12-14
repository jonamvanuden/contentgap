"""LLM judge: does a video title actually answer a search phrase?

The embedding model knows the topic but not the intent ("is this a tutorial?").
This asks a local LLM via Ollama — free, no quota.

Config in .env (optional):
  OLLAMA_URL=http://localhost:11434
  OLLAMA_MODEL=qwen-coder-32b-pro:latest   (qwen2.5vl:latest = faster but more lenient)

Test:  python -m gap.judge "claude code tutorial" "Claude Code Explained in 60 Seconds" "24/7 Live stream"
"""
import json, logging, os, sys

import requests
from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("gap")

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen-coder-32b-pro:latest")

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
    """[True/False per title]. Returns [None, ...] if Ollama fails, so callers can fall back."""
    if not titles:
        return []
    numbered = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(titles))
    schema = {
        "type": "object",
        "properties": {"answers": {"type": "array", "items": {"type": "boolean"}}},
        "required": ["answers"],
    }
    try:
        r = requests.post(f"{OLLAMA_URL}/api/chat", json={
            "model": OLLAMA_MODEL,
            "messages": [{"role": "user", "content": PROMPT.format(phrase=phrase, titles=numbered)}],
            "format": schema,          # Ollama forces valid JSON in this shape
            "stream": False,
            "options": {"temperature": 0},
        }, timeout=120)
        r.raise_for_status()
        answers = json.loads(r.json()["message"]["content"])["answers"]
    except (requests.RequestException, ValueError, KeyError) as e:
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
    print(f"model: {OLLAMA_MODEL}")
    for title, ok in zip(titles, judge_titles(phrase, titles)):
        print(f"{ {True: 'YES', False: ' - ', None: ' ? '}[ok] }  {title}")
