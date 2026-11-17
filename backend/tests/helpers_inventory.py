"""A deterministic fake embedding endpoint for the Inventory tests: words land in fixed slots, so texts that share words are close (cosine)."""

import json
import math
import re
import zlib

import httpx

EMB = "https://openrouter.test/api/v1/embeddings"


def fake_vec(text: str, dim: int = 1536) -> list[float]:
    v = [0.0] * dim
    for w in set(re.findall(r"\w+", (text or "").lower())):
        v[zlib.crc32(w.encode()) % dim] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def embeddings_handler(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    texts = body["input"] if isinstance(body["input"], list) else [body["input"]]
    return httpx.Response(200, json={"object": "list", "model": body["model"], "data": [{"object": "embedding", "index": i, "embedding": fake_vec(t)} for i, t in enumerate(texts)],
                                     "usage": {"prompt_tokens": 5 * len(texts), "total_tokens": 5 * len(texts), "cost": 0.0001}})
