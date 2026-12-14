"""One function to ask an LLM for JSON — locally (Ollama) or in the cloud (DeepInfra).

Each task picks its provider + model in .env:

  # topic labeling (gap/topics.py)
  TOPICS_PROVIDER=deepinfra                        # or: ollama (default)
  TOPICS_MODEL=deepseek-ai/DeepSeek-V4-Flash-0731  # optional, this is the DeepInfra default

  # relevance judge (gap/judge.py)
  JUDGE_PROVIDER=ollama                            # or: deepinfra
  JUDGE_MODEL=qwen-coder-32b-pro:latest

  # course of action (gap/advisor.py); falls back to TOPICS_PROVIDER
  ADVISOR_PROVIDER=deepinfra
  ADVISOR_MODEL=...

  DEEPINFRA_API_KEY=...                            # needed for deepinfra
  OLLAMA_URL=http://localhost:11434                # optional
"""
import json, logging, os

import requests
from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("gap")

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
DEEPINFRA_URL = "https://api.deepinfra.com/v1/openai/chat/completions"
DEEPINFRA_API_KEY = os.environ.get("DEEPINFRA_API_KEY")

DEFAULT_MODELS = {
    "ollama": {"topics": "qwen2.5vl:latest", "judge": "qwen-coder-32b-pro:latest", "advisor": "qwen2.5vl:latest"},
    "deepinfra": {"topics": "deepseek-ai/DeepSeek-V4-Flash-0731", "judge": "deepseek-ai/DeepSeek-V4-Flash-0731",
                  "advisor": "deepseek-ai/DeepSeek-V4-Flash-0731"},
}


def settings(task):
    """(provider, model) for a task ("topics", "judge" or "advisor") from .env, with defaults."""
    fallback = os.environ.get("TOPICS_PROVIDER", "ollama") if task == "advisor" else "ollama"
    provider = os.environ.get(f"{task.upper()}_PROVIDER", fallback).lower()
    if provider not in DEFAULT_MODELS:
        raise SystemExit(f"{task.upper()}_PROVIDER must be 'ollama' or 'deepinfra', not {provider!r}")
    model = os.environ.get(f"{task.upper()}_MODEL") or DEFAULT_MODELS[provider][task]
    return provider, model


def chat_json(task, prompt, schema, num_ctx=8192, timeout=300):
    """Send one prompt, get parsed JSON back. Raises on failure — callers decide the fallback."""
    provider, model = settings(task)

    if provider == "ollama":
        r = requests.post(f"{OLLAMA_URL}/api/chat", json={
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "format": schema,                        # Ollama forces this exact JSON shape
            "stream": False,
            "options": {"temperature": 0, "num_ctx": num_ctx},
        }, timeout=timeout)
        r.raise_for_status()
        return json.loads(r.json()["message"]["content"])

    if not DEEPINFRA_API_KEY:
        raise SystemExit("DEEPINFRA_API_KEY missing in .env")
    r = requests.post(DEEPINFRA_URL, headers={"Authorization": f"Bearer {DEEPINFRA_API_KEY}"}, json={
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "response_format": {"type": "json_object"},  # valid JSON; the shape comes from the prompt
        "temperature": 0,
    }, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    usage = data.get("usage", {})
    log.debug("deepinfra %s: %s in / %s out tokens", model, usage.get("prompt_tokens"), usage.get("completion_tokens"))
    return json.loads(data["choices"][0]["message"]["content"])
