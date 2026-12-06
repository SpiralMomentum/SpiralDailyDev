"""운영 규칙 4절 R2~R6 을 순서가 있는 수정 후보 목록으로 바꾼 순수 함수.

입력은 바꾸지 않는다. 이미지 읽기(PIL)만 부수효과다.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from PIL import Image

from marketing_auto.autofix.crop import suggest_for
from marketing_auto.bridge import content_bbox_crop, suggest_crop


@dataclass(frozen=True)
class Fix:
    rule: str
    step: int
    slide: int
    profile_add: Mapping[str, dict]   # 새 화면 이름 -> 프로필 항목
    slide_patch: Mapping[str, Any]    # 그 장 카피에 덮어쓸 키


@dataclass(frozen=True)
class Escalate:
    rule: str
    slide: int
    warning: str
    reason: str


_FULL = [0, 0, 1, 1]


def _crop_of(entry: Mapping) -> list[float]:
    return list(entry.get("crop") or _FULL)


def _height(entry: Mapping) -> float:
    c = _crop_of(entry)
    return round(c[3] - c[1], 2)


def same_shot_names(screens: Mapping[str, dict], name: str) -> list[str]:
    """같은 shot 을 쓰는 다른 화면 이름 (등록 순서, 자신과 `__r` 이름 제외)."""
    shot = screens[name]["shot"]
    return [n for n, e in screens.items() if n != name and "__r" not in n and e["shot"] == shot]


def _target(slide: Mapping) -> str:
    s = slide["screen"]
    return s[-1] if isinstance(s, (list, tuple)) else s


def _screen_patch(slide: Mapping, new_name: str) -> dict:
    """대상(마지막) 화면만 new_name 으로 바꾼 screen 값."""
    s = slide["screen"]
    if isinstance(s, (list, tuple)):
        return {"screen": [*s[:-1], new_name]}
    return {"screen": new_name}


def _escalate(rule: str, i: int, warning: str, reason: str) -> Escalate:
    return Escalate(rule=rule, slide=i, warning=warning, reason=reason)


def _r2(i, slide, screens, shots, empty_band, warning) -> list:
    name = _target(slide)
    entry = screens[name]
    out: list = []
    img = Image.open(shots[entry["shot"]])
    sug = suggest_for(img, entry.get("crop"))
    if list(sug) != _crop_of(entry):
        new = f"{name}__r2"
        out.append(Fix("R2", 1, i, {new: {"shot": entry["shot"], "crop": list(sug)}}, _screen_patch(slide, new)))
    others = sorted(same_shot_names(screens, name), key=empty_band)  # 정렬은 안정: 같으면 등록 순서
    out += [Fix("R2", 2, i, {}, _screen_patch(slide, n)) for n in others]
    out.append(_escalate("R2", i, warning, "R2 빈 구간: 같은 shot 의 대안 소진, 스크린샷 시나리오 변경 필요"))
    return out


def _r3(i, slide, screens, shots, warning) -> list:
    name = _target(slide)
    entry = screens[name]
    cur = _height(entry)
    x0, y0, x1, _ = _crop_of(entry)
    taller = [n for n in same_shot_names(screens, name) if _height(screens[n]) > cur]
    taller.sort(key=lambda n: _height(screens[n]))  # 안정 정렬
    out: list = [Fix("R3", 1, i, {}, _screen_patch(slide, n)) for n in taller]
    if cur < 1.0:
        img = Image.open(shots[entry["shot"]])
        new = f"{name}__r3"
        k = round(cur * 100) + 1
        while k <= 100:
            h = k / 100
            if h >= 1.0:
                crop = content_bbox_crop(img)
            else:
                crop = suggest_crop(img, round(h, 2), current_y0=y0)
            kept = [x0, crop[1], x1, crop[3]]  # x 범위는 원래 크롭 유지, y 창만 제안값
            out.append(Fix("R3", 2, i, {new: {"shot": entry["shot"], "crop": kept}}, _screen_patch(slide, new)))
            k += 1
    out.append(_escalate("R3", i, warning, "R3 노출 높이: 크롭 높이 후보 소진"))
    return out


def candidates(kind: str, slide_index: int, slide: Mapping, screens: Mapping[str, dict],
               shots: Sequence[Path], empty_band: Callable[[str], float],
               *, warning: str = "") -> list:
    """경고 종류별 수정 후보 (규칙 순서대로). 마지막 원소는 항상 Escalate."""
    i = slide_index
    if kind == "empty_band":
        return _r2(i, slide, screens, shots, empty_band, warning)
    if kind == "visible_height":
        return _r3(i, slide, screens, shots, warning)
    if kind == "scale":
        out: list = []
        s = slide["screen"]
        if isinstance(s, (list, tuple)) and len(s) >= 2:
            out.append(Fix("R4", 1, i, {}, {"screen": s[0]}))
        out.append(_escalate("R4", i, warning, "R4 화면 배율: 스타일 선택 문제, 사용자 보고"))
        return out
    if kind == "caption_overflow":
        return [Fix("R6", 1, i, {}, {"__regen__": True}),
                _escalate("R6", i, warning, "R6 캡션 넘침: 카피 재생성 후에도 남음")]
    reasons = {
        "visible_width": "R5 가로 노출: 템플릿 문제",
        "contrast": "R1 대비: 렌더러 규칙 버그",
    }
    rule = {"visible_width": "R5", "contrast": "R1"}.get(kind, "-")
    return [_escalate(rule, i, warning, reasons.get(kind, f"{kind}: 수정 규칙 없음"))]
