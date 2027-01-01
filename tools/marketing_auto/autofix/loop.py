"""측정 기반 자동 수정 루프: 조합(말투 x 스타일 x 비율) 하나를 재고, 경고마다 규칙 후보를 순서대로
시도해 '그 장 경고가 줄고 어느 장에도 새 경고 종류가 생기지 않는' 첫 후보만 채택한다.

상태(장 목록, 추가 화면 프로필)는 매번 새로 만든다. 취소는 이전 상태를 그대로 쓰는 것이다.
부수효과는 측정(이미지 읽기)뿐이다.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Sequence

from marketing_auto.autofix.rules import Escalate, Fix, candidates
from marketing_auto.bridge import STYLES, kind, measure_slide, style_preset, vertical
from marketing_auto.normalize.headline import settle_caption

REGEN_KEY = "__regen__"


@dataclass(frozen=True)
class ComboKey:
    voice: str
    style: str
    aspect: str  # "1:1" | "9:16"

    @property
    def id(self) -> str:
        return f"{self.voice}_{self.style}_{self.aspect.replace(':', 'x')}"


@dataclass(frozen=True)
class ComboResult:
    key: ComboKey
    slides: tuple[dict, ...]
    profile_add: Mapping[str, dict]
    fixes: tuple[dict, ...]
    escalations: tuple[Escalate, ...]
    metrics: tuple[dict, ...]
    warnings: tuple[tuple[str, ...], ...]
    regen_requested: bool


@dataclass(frozen=True)
class _State:
    slides: tuple[dict, ...]
    profile_add: Mapping[str, dict]


def apply_profile(profile: Mapping, profile_add: Mapping[str, dict]) -> dict:
    """추가 화면을 덮은 새 프로필. 입력은 바꾸지 않는다."""
    return {**profile, "screens": {**profile["screens"], **profile_add}}


def build_preset(key: ComboKey, slides: Sequence[dict], profile: Mapping, style: Mapping | None = None) -> dict:
    """style 을 주지 않으면 기존 스타일 그대로 (normalize 층은 글자 크기 등을 맞춘 스타일을 준다)."""
    style = STYLES[key.style] if style is None else style
    flat = style_preset(key.id, list(slides), profile, style)
    preset = vertical(flat) if key.aspect == "9:16" else flat
    return settle_caption(preset) if style.get("settle_caption") and style["visual"] == "screen" else preset


def measure_all(preset: Mapping, shots: Sequence[Path]) -> list[dict]:
    return [measure_slide(preset, i, shots) for i in range(len(preset["slides"]))]


def _target(slide: Mapping) -> str:
    s = slide["screen"]
    return s[-1] if isinstance(s, (list, tuple)) else s


def _with_target(slide: Mapping, name: str) -> dict:
    """대상(마지막) 화면만 name 으로 바꾼 장."""
    s = slide["screen"]
    return {**slide, "screen": [*s[:-1], name] if isinstance(s, (list, tuple)) else name}


def _replace(slides: tuple[dict, ...], i: int, slide: dict) -> tuple[dict, ...]:
    return slides[:i] + (slide,) + slides[i + 1:]


def _apply(state: _State, fix: Fix) -> _State:
    i = fix.slide
    return _State(slides=_replace(state.slides, i, {**state.slides[i], **fix.slide_patch}),
                  profile_add={**state.profile_add, **fix.profile_add})


def _kinds(rows: Sequence[Mapping]) -> list[set[str]]:
    return [{kind(w) for w in r["warnings"]} for r in rows]


def adoptable(before: Sequence[Mapping], after: Sequence[Mapping], i: int) -> bool:
    """채택 조건: 장 i 의 경고 수가 줄고, 다른 장의 경고 수는 늘지 않으며,
    모든 장에서 경고 종류가 이전의 부분집합."""
    counts = [(len(b["warnings"]), len(a["warnings"])) for b, a in zip(before, after)]
    fewer = counts[i][1] < counts[i][0]
    no_more = all(na <= nb for j, (nb, na) in enumerate(counts) if j != i)
    return fewer and no_more and all(a <= b for a, b in zip(_kinds(after), _kinds(before)))


def _next_warning(rows: Sequence[Mapping], skipped: frozenset) -> tuple[int, str] | None:
    """장 순서, 경고 순서로 처음 만나는 (건너뛰지 않은) 경고."""
    return next(((i, w) for i, r in enumerate(rows) for w in r["warnings"] if (i, kind(w)) not in skipped), None)


def fix_combo(key: ComboKey, slides: Sequence[dict], profile: Mapping, shots: Sequence[Path],
              *, max_rounds: int = 4, style: Mapping | None = None) -> ComboResult:
    """한 조합의 경고를 규칙 후보로 고친다. 라운드 = 경고 하나 처리 (그 경고의 후보를 채택까지 차례로 시도).
    후보는 지연 생성되므로 채택 뒤의 후보는 계산하지 않는다."""
    def measure(state: _State) -> list[dict]:
        return measure_all(build_preset(key, state.slides, apply_profile(profile, state.profile_add), style), shots)

    band_cache: dict[tuple[int, str], float] = {}   # 수정을 채택하면 새로 비운다 (상태가 바뀌므로)

    def empty_band_for(state: _State, i: int) -> Callable[[str], float]:
        def empty_band(name: str) -> float:
            if (i, name) not in band_cache:
                trial = _State(_replace(state.slides, i, _with_target(state.slides[i], name)), state.profile_add)
                prof = apply_profile(profile, trial.profile_add)
                row = measure_slide(build_preset(key, trial.slides, prof, style), i, shots)
                band_cache[(i, name)] = row["metrics"].get("empty_band_pct", float("inf"))
            return band_cache[(i, name)]
        return empty_band

    state = _State(tuple(slides), {})
    rows = measure(state)
    fixes: list[dict] = []
    escalations: list[Escalate] = []
    skipped: frozenset = frozenset()
    regen = False
    rnd = 0
    while rnd < max_rounds and not regen:
        found = _next_warning(rows, skipped)
        if found is None:
            break
        rnd += 1
        i, w = found
        k = kind(w)
        screens = apply_profile(profile, state.profile_add)["screens"]
        for cand in candidates(k, i, state.slides[i], screens, shots, empty_band_for(state, i), warning=w):
            if isinstance(cand, Escalate):
                escalations.append(cand)
                skipped = skipped | {(i, k)}
                break
            if cand.slide_patch.get(REGEN_KEY):
                regen = True
                break
            trial = _apply(state, cand)
            trial_rows = measure(trial)
            if adoptable(rows, trial_rows, i):
                fixes.append({"round": rnd, "slide": i, "rule": cand.rule, "step": cand.step, "warning": w,
                              "before": {k: state.slides[i].get(k) for k in cand.slide_patch},
                              "patch": dict(cand.slide_patch), "profile_add": dict(cand.profile_add),
                              "warnings_before": list(rows[i]["warnings"]),
                              "warnings_after": list(trial_rows[i]["warnings"])})
                state, rows = trial, trial_rows
                band_cache = {}
                break
    return ComboResult(
        key=key, slides=state.slides, profile_add=dict(state.profile_add), fixes=tuple(fixes),
        escalations=tuple(escalations), metrics=tuple(r["metrics"] for r in rows),
        warnings=tuple(tuple(r["warnings"]) for r in rows), regen_requested=regen,
    )
