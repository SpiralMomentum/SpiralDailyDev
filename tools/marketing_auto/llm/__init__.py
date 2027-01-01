"""교체 가능한 모델 백엔드와 팩토리."""
from __future__ import annotations

from pathlib import Path

from marketing_auto.config import Config
from marketing_auto.llm.base import Provider, ProviderUnavailable, extract_json
from marketing_auto.llm.cache import CachedProvider
from marketing_auto.llm.command import CommandProvider
from marketing_auto.llm.fixture import FixtureProvider
from marketing_auto.llm.ollama import OllamaProvider

__all__ = [
    "Provider", "ProviderUnavailable", "extract_json", "CachedProvider",
    "CommandProvider", "FixtureProvider", "OllamaProvider", "make_provider",
]


def make_provider(cfg: Config, cache_dir: Path) -> Provider:
    if cfg.llm == "ollama":
        if not cfg.model:
            raise ValueError("MKT_AUTO_MODEL 이 비어 있다")
        return CachedProvider(OllamaProvider(cfg.ollama_host, cfg.model, cfg.seed), cache_dir)
    if cfg.llm == "command":
        return CachedProvider(CommandProvider(cfg.llm_cmd), cache_dir)
    if cfg.llm == "fixture":
        raise ValueError("fixture 는 FixtureProvider 를 직접 만든다")
    raise ValueError(f"알 수 없는 MKT_AUTO_LLM: {cfg.llm}")
