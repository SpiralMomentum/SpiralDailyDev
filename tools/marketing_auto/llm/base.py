"""모델 백엔드 공통 계약과 JSON 추출."""
from __future__ import annotations

import json
import re
from typing import Protocol


class ProviderUnavailable(Exception):
    """백엔드를 쓸 수 없음(서버 미실행, 실행 파일 없음 등)."""


class Provider(Protocol):
    name: str
    model: str

    def generate(self, messages: list[dict], schema: dict) -> str: ...


_FENCE = re.compile(r"```[a-zA-Z]*\n?")


def _match_end(text: str, start: int) -> int:
    """text[start] == '{' 에 짝 맞는 '}' 의 위치. 문자열/이스케이프 안의 중괄호는 무시. 없으면 -1."""
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
    return -1


def extract_json(text: str) -> dict:
    """응답에서 첫 JSON 객체를 꺼낸다. 코드펜스/앞뒤 설명 허용. 실패 시 ValueError."""
    body = _FENCE.sub("", text)
    start = body.find("{")
    if start < 0:
        raise ValueError("JSON 객체를 찾지 못했다")
    end = _match_end(body, start)
    if end < 0:
        raise ValueError("JSON 중괄호가 닫히지 않았다")
    try:
        value = json.loads(body[start:end + 1])
    except json.JSONDecodeError as e:
        raise ValueError(f"JSON 파싱 실패: {e}") from e
    if not isinstance(value, dict):
        raise ValueError("JSON 객체가 아니다")
    return value
