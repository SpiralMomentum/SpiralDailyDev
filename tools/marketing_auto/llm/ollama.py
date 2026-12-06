"""Ollama 로컬 모델 백엔드."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from marketing_auto.llm.base import ProviderUnavailable

TIMEOUT_SEC = 600


class OllamaProvider:
    name = "ollama"

    def __init__(self, host: str, model: str, seed: int):
        self.host = host.rstrip("/")
        self.model = model
        self.seed = seed

    def generate(self, messages: list[dict], schema: dict) -> str:
        body = json.dumps({
            "model": self.model, "messages": messages, "format": schema, "stream": False,
            "options": {"temperature": 0, "seed": self.seed},
        }, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{self.host}/api/chat", data=body, headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
                return json.loads(resp.read().decode("utf-8"))["message"]["content"]
        except urllib.error.HTTPError as e:
            excerpt = e.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"ollama HTTP {e.code}: {excerpt}") from e
        except urllib.error.URLError as e:
            raise ProviderUnavailable(f"ollama serve 실행 필요: {self.host}") from e
        except ConnectionError as e:
            raise ProviderUnavailable(f"ollama serve 실행 필요: {self.host}") from e
