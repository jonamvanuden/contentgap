import json, logging
from gap.http import cached_get_json
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

data = cached_get_json(
    "https://suggestqueries.google.com/complete/search",
    {"client": "firefox", "ds": "yt", "q": "claude code"},
)
print(json.dumps(data, indent=2, ensure_ascii=False))