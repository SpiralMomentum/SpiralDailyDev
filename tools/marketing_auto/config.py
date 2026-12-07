"""설정 로딩. 우선순위: 기본값 < .env < 환경변수."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from marketing_auto.bridge import AUTO_DIR, merge_sources, parse_env

DEFAULTS: Mapping[str, str] = {
    "MKT_AUTO_LLM": "ollama",
    "MKT_AUTO_MODEL": "qwen3:14b",
    "MKT_AUTO_OLLAMA_HOST": "http://localhost:11434",
    "MKT_AUTO_LLM_CMD": "",
    "MKT_AUTO_SEED": "42",
}


@dataclass(frozen=True)
class Config:
    llm: str
    model: str
    ollama_host: str
    llm_cmd: str
    seed: int


def _seed(raw: str) -> int:
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"MKT_AUTO_SEED 는 정수여야 한다: {raw!r}") from None


def build_config(values: Mapping[str, str]) -> Config:
    """병합된 키-값 -> Config (순수 함수). 빈 값은 기본값으로 대체. 시드가 정수가 아니면 ValueError."""
    v = {**DEFAULTS, **values}
    return Config(
        llm=v["MKT_AUTO_LLM"],
        model=v["MKT_AUTO_MODEL"],
        ollama_host=v["MKT_AUTO_OLLAMA_HOST"],
        llm_cmd=v["MKT_AUTO_LLM_CMD"],
        seed=_seed(v["MKT_AUTO_SEED"]),
    )


def load_config(env: Mapping[str, str] | None = None, env_file: Path = AUTO_DIR / ".env") -> Config:
    """env 가 None 이면 os.environ 사용."""
    file_vals = parse_env(env_file.read_text(encoding="utf-8")) if env_file.exists() else {}
    env = os.environ if env is None else env
    return build_config(merge_sources(DEFAULTS, file_vals, {k: env[k] for k in DEFAULTS if k in env}))
