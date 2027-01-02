"""모델로 말투별 카피를 만들고 lint 를 통과한 것만 받는다. 실패 사유는 다음 시도의 프롬프트로 되돌린다."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from marketing_auto.copygen.lint import lint_slides, web_errors
from marketing_auto.copygen.prompt import SCHEMA, build_messages
from marketing_auto.inputs import Fact, facts_numbers
from marketing_auto.web.sites import is_web
from marketing_auto.llm import Provider, extract_json

MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class VoiceResult:
    voice: str
    slides: tuple[dict, ...] | None
    attempts: int
    errors: tuple[str, ...]


def _check(text: str, app: Mapping, fact_nums: frozenset[int]) -> tuple[list[dict] | None, list[str]]:
    """응답 한 번을 검사한다. (슬라이드, 실패 사유). 통과하면 사유가 빈 목록이다."""
    try:
        data = extract_json(text)
    except ValueError as e:
        return None, [f"JSON 형식 오류: {e}"]
    slides = data.get("slides") if isinstance(data, dict) else None
    if not isinstance(slides, list):
        return None, ["slides 필드가 없거나 목록이 아님"]
    errs = lint_slides(slides, screens=app["screens"], facts_numbers=fact_nums,
                       app_name=app["name"], register=app["register"])
    errs = errs or (web_errors(slides) if is_web(app) else [])
    return (None if errs else slides), errs


def generate_voice(provider: Provider, app: Mapping, voice: str, voice_desc: str,
                   facts: Sequence[Fact], *, max_attempts: int = MAX_ATTEMPTS,
                   initial_errors: Sequence[str] = ()) -> VoiceResult:
    """initial_errors 는 첫 시도 프롬프트에 넣을 고칠 점(예: 캡션 넘침 재생성)."""
    fact_nums = facts_numbers(facts)
    errors: tuple[str, ...] = tuple(initial_errors)
    for attempt in range(1, max_attempts + 1):
        text = provider.generate(build_messages(app, voice, voice_desc, facts, errors), SCHEMA)
        slides, errs = _check(text, app, fact_nums)
        if slides is not None:
            return VoiceResult(voice, tuple(slides), attempt, ())
        errors = tuple(errs)
    return VoiceResult(voice, None, max_attempts, errors)


def generate_copy(provider: Provider, app: Mapping, voices: Mapping[str, str],
                  facts: Sequence[Fact]) -> dict[str, VoiceResult]:
    return {v: generate_voice(provider, app, v, desc, facts) for v, desc in voices.items()}
