"""고정 응답 백엔드(테스트/재현용)."""
from __future__ import annotations

from typing import Sequence


class FixtureProvider:
    name = "fixture"
    model = "fixture"

    def __init__(self, responses: Sequence[str]):
        if not responses:
            raise ValueError("responses 가 비었다")
        self._responses = tuple(responses)
        self._i = 0

    def generate(self, messages: list[dict], schema: dict) -> str:
        r = self._responses[min(self._i, len(self._responses) - 1)]
        self._i += 1
        return r
