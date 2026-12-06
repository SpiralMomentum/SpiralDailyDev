"""응답 캐시. 같은 (provider, model, messages, schema) 는 한 번만 호출한다."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from marketing_auto.llm.base import Provider


def cache_key(name: str, model: str, messages: list[dict], schema: dict) -> str:
    raw = json.dumps([name, model, messages, schema], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class CachedProvider:
    def __init__(self, inner: Provider, cache_dir: Path):
        self.inner = inner
        self.cache_dir = Path(cache_dir)
        self.name = inner.name
        self.model = inner.model

    def generate(self, messages: list[dict], schema: dict) -> str:
        path = self.cache_dir / f"{cache_key(self.name, self.model, messages, schema)}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))["response"]
        response = self.inner.generate(messages, schema)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".tmp{os.getpid()}")
        tmp.write_text(json.dumps({"response": response}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
        return response
