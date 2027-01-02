"""카피 생성 프롬프트와 출력 스키마. 순수 함수만 둔다. lint 상수를 그대로 써서 규칙이 어긋나지 않게 한다."""
from __future__ import annotations

from typing import Mapping, Sequence

from marketing_auto.copygen import lint
from marketing_auto.inputs import Fact
from marketing_auto.web.sites import is_web

_APP_NAME_TOKEN = "{{app.name}}"
_VARIANT_MARK = "__r"

SCHEMA: dict = {
    "type": "object",
    "properties": {"slides": {
        "type": "array", "minItems": lint.SLIDE_COUNT, "maxItems": lint.SLIDE_COUNT,
        "items": {
            "type": "object",
            "properties": {
                "headline": {"type": "string"},
                "body": {"type": "string"},
                "screen": {"anyOf": [{"type": "string"},
                                     {"type": "array", "minItems": 1,
                                      "items": {"type": "string"}}]},
                "with": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["headline", "body", "screen"],
        },
    }},
    "required": ["slides"],
}


def _system_prompt(web: bool = False) -> str:
    rules = (
        f"- 슬라이드는 정확히 {lint.SLIDE_COUNT}장이다.",
        f"- headline 은 {lint.MAX_HEADLINE_LINES}줄 이하, 모든 줄(headline, body)은 {lint.MAX_LINE_CHARS}자 이하다. "
        "줄바꿈은 JSON 문자열 안에서 \\n 으로 쓴다.",
        f"- 강조는 [[강조할 말]] 형태이고 한 장에 최대 {lint.MAX_EMPHASIS}개다. [[ ]] 표시는 글자 수에 세지 않는다.",
        f"- {'서비스' if web else '앱'} 이름은 {_APP_NAME_TOKEN} 로 쓸 수 있다. 글자 수는 실제 {'서비스' if web else '앱'} 이름으로 센다.",
        *(("- 웹사이트다. '앱', '다운로드', '설치' 라는 말을 쓰지 않는다.",) if web else ()),
        "- 문장은 해요체로 쓴다. 합쇼체(-습니다, -입니다)와 평서 종결(-다, -이다, -있다)은 쓰지 않는다.",
        "- 사실 목록에 없는 기능, 수치, 효과는 쓰지 않는다. 숫자는 사실 목록에 있는 것만 쓴다.",
        "- 금지어: " + ", ".join(lint.BANNED) + ".",
        f"- screen 은 아래 화면 이름 중에서 고른다. 나란히 보여 줄 화면은 최대 {lint.MAX_SIDE_BY_SIDE}개(목록), "
        f"with 를 포함한 화면 합계는 최대 {lint.MAX_SCREENS_TOTAL}개다.",
        "- 출력은 JSON 하나뿐이다: "
        '{"slides":[{"headline":"...","body":"...","screen":"화면 이름","with":["화면 이름"]}]} (with 는 생략 가능).',
    )
    return f"당신은 {'웹 서비스' if web else '앱 스토어'} 홍보 이미지의 짧은 카피를 쓰는 한국어 카피라이터다.\n규칙:\n" + "\n".join(rules)


def _screen_names(app: Mapping) -> list[str]:
    return [k for k in app["screens"] if _VARIANT_MARK not in k]


def _user_prompt(app: Mapping, voice: str, voice_desc: str,
                 facts: Sequence[Fact], errors: Sequence[str]) -> str:
    parts = [
        f"{'서비스' if is_web(app) else '앱'} 이름: {app['name']}",
        f"말투: {voice} - {voice_desc}",
        "사실 목록:",
        *(f"{n}. {f.text}" for n, f in enumerate(facts, 1)),
        # 화면 이름을 사실 문장 끝에 붙이면 작은 모델이 문구에 그대로 베낀다
        "각 사실이 보이는 화면 (screen 필드에만 쓰고 headline, body 에는 쓰지 않는다):",
        *(f"{n}번 사실 = {f.screen}" for n, f in enumerate(facts, 1)),
        "쓸 수 있는 화면 이름: " + ", ".join(_screen_names(app)),
    ]
    if errors:
        parts += ["이전 시도가 다음 규칙을 어겼다. 모두 고쳐서 다시 써라:", *(f"- {e}" for e in errors)]
    return "\n".join(parts)


def build_messages(app: Mapping, voice: str, voice_desc: str, facts: Sequence[Fact],
                   errors: Sequence[str] = ()) -> list[dict]:
    return [
        {"role": "system", "content": _system_prompt(is_web(app))},
        {"role": "user", "content": _user_prompt(app, voice, voice_desc, facts, errors)},
    ]
