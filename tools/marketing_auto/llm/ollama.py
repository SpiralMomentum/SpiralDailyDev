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
        self.cache_tag = f"{model}@seed{seed}@{self.host}@nothink"

    def generate(self, messages: list[dict], schema: dict) -> str:
        body = json.dumps({
            "model": self.model, "messages": messages, "format": schema, "stream": False,
            "think": False,    # 켜면 qwen3 가 생각을 끝내지 못해 시간 초과가 났다 (온도 0 이라 재시도해도 같다)
            "options": {"temperature": 0, "seed": self.seed},
        }, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{self.host}/api/chat", data=body, headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise ProviderUnavailable(
                    f"ollama 에 모델이 없음: ollama pull {self.model} 을 실행하세요 ({self.host})") from e
            excerpt = e.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"ollama HTTP {e.code}: {excerpt}") from e
        except urllib.error.URLError as e:
            raise ProviderUnavailable(f"ollama serve 실행 필요: {self.host}") from e
        except ConnectionError as e:
            raise ProviderUnavailable(f"ollama serve 실행 필요: {self.host}") from e
        except TimeoutError as e:
            raise RuntimeError(f"ollama 응답 시간 초과({TIMEOUT_SEC}s): {self.host}") from e
        return _content(raw)


def _content(raw: str) -> str:
    """응답 본문 -> message.content. 형식이 다르면 RuntimeError (앞부분을 붙인다)."""
    try:
        content = json.loads(raw)["message"]["content"]
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        raise RuntimeError(f"ollama 응답 형식 오류({type(e).__name__}): {raw[:500]}") from e
    if not isinstance(content, str):
        raise RuntimeError(f"ollama 응답 content 가 문자열이 아님: {raw[:500]}")
    return content
