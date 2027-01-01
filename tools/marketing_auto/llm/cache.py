"""응답 캐시. 같은 (provider, cache_tag, messages, schema) 는 한 번만 호출한다.

cache_tag 는 백엔드가 응답을 바꾸는 설정(모델, 시드, 호스트, 명령)을 묶은 문자열이다. 없으면 model.
읽을 수 없는 캐시 파일은 없는 것으로 보고 다시 만든다.
"""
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
        self.cache_tag = getattr(inner, "cache_tag", inner.model)

    def generate(self, messages: list[dict], schema: dict) -> str:
        path = self.cache_dir / f"{cache_key(self.name, self.cache_tag, messages, schema)}.json"
        cached = _read(path)
        if cached is not None:
            return cached
        response = self.inner.generate(messages, schema)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".tmp{os.getpid()}")
        tmp.write_text(json.dumps({"response": response}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
        return response


def _read(path: Path) -> str | None:
    """캐시된 응답. 파일이 없거나 깨졌거나 형식이 다르면 None."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    response = data.get("response") if isinstance(data, dict) else None
    return response if isinstance(response, str) else None
