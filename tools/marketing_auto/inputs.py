"""생성 입력: 사실 목록, 말투 정의, 렌더 조합. 파일 읽기 외에는 순수 함수."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping

import yaml

from marketing_auto.bridge import AUTO_DIR, PREMIUM_STYLES, STYLES, WEB_STYLES, default_copy, load_app
from marketing_auto.web.sites import is_web

_FACTS_DIR = AUTO_DIR / "facts"
_VOICES_FILE = AUTO_DIR / "voices.yaml"
LEGACY_PREFIX = "legacy_"
VIDEO_COMBO_COUNT = 2


@dataclass(frozen=True)
class Fact:
    text: str
    screen: str
    numbers: tuple[int, ...]


def _read_yaml(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_facts(app_id: str) -> tuple[Fact, ...]:
    """facts/<app_id>.yaml 을 읽는다. 화면 이름이 프로필에 없으면 ValueError."""
    screens = load_app(app_id)["screens"]
    facts = tuple(
        Fact(text=r["text"], screen=r["screen"],
             numbers=tuple(int(n) for n in r.get("numbers") or ()))
        for r in _read_yaml(_FACTS_DIR / f"{app_id}.yaml")
    )
    for f in facts:
        if f.screen not in screens:
            raise ValueError(f"{app_id}: 사실 '{f.text}' 의 화면 '{f.screen}' 이 프로필에 없음")
    return facts


def facts_numbers(facts: Iterable[Fact]) -> frozenset[int]:
    return frozenset(n for f in facts for n in f.numbers)


def load_voice_defs() -> dict[str, str]:
    return dict(_read_yaml(_VOICES_FILE))


def _copy_data(app: Mapping) -> Mapping:
    """기존 카피. 웹 서비스는 기존 카피가 없다."""
    return {} if is_web(app) else _read_yaml(default_copy(app)) or {}


def voice_names(app: Mapping) -> list[str]:
    """만들 말투. 기존 카피가 있으면 그 말투, 웹 서비스는 voices.yaml 의 전부."""
    return list(load_voice_defs()) if is_web(app) else list(existing_voices(app))


def existing_voices(app: Mapping) -> dict[str, list[dict]]:
    """기존 카피의 말투(파일 순서 유지). legacy_ 로 시작하는 것은 제외."""
    voices = _copy_data(app).get("voices") or {}
    return {k: list(v) for k, v in voices.items() if not k.startswith(LEGACY_PREFIX)}


def combos_for(app: Mapping, voice_names: Iterable[str],
               only: Iterable[tuple[str, str]] | None = None) -> list[tuple[str, str]]:
    """렌더 조합. 카피 파일 combos 가 있으면 그 순서대로 voice_names 에 있는 것만,
    없으면 정렬된 말투 x 정렬된 스타일.
    combos 에 적히지 않은 고급형 스타일은 only 로 지목했을 때만 뒤에 덧붙인다.
    (tools/marketing/audit.py 의 폴백은 STYLES 선언 순서를 쓰지만 여기서는 계획대로 정렬한다.)"""
    names = frozenset(voice_names)
    if is_web(app):      # 기본은 고급형과 PC 화면 스타일만. 나머지는 지목했을 때 덧붙인다
        listed = [(v, s) for v in sorted(names) for s in sorted({*PREMIUM_STYLES, *WEB_STYLES})]
        return listed + sorted({(v, s) for v, s in only or () if v in names and s in STYLES} - set(listed))
    declared = _copy_data(app).get("combos")
    if declared:
        listed = [(v, s) for v, s in declared if v in names]
        asked = sorted({(v, s) for v, s in only or () if v in names and s in PREMIUM_STYLES})
        return listed + [c for c in asked if c not in listed]
    return [(v, s) for v in sorted(names) for s in sorted(STYLES) if s not in WEB_STYLES]


def video_combos(combos: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    return list(combos)[:VIDEO_COMBO_COUNT]
