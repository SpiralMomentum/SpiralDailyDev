"""장마다 보여 줄 화면을 정한다. 모델은 '어느 스크린샷인지'만 제안하고, 크롭과 배치는 여기서 정한다.

규칙
  1. 나란히 놓기를 쓰지 않는다 (화면이 절반으로 줄어 글자를 읽기 어렵다). 첫 화면 하나만 쓴다.
  2. 크롭은 깨끗한 자리에서만 시작한다 (crops.py). 앞 장에서 보인 부분과 겹치지 않는 자리를 먼저 고른다.
  3. 겹침 스타일은 항상 두 장이고, 뒤 카드는 앞 카드와 다른 스크린샷이다.
같은 입력이면 같은 결과가 나온다.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Mapping, Sequence

from PIL import Image

from marketing_auto.bridge import measure_slide, style_preset, vertical
from marketing_auto.inputs import Fact
from marketing_auto.normalize.crops import clean_end, clean_starts, side_crop
from marketing_auto.normalize.headline import fit_size, shape_slide
from marketing_auto.premium.lift import blank_top, starts_item
from template.checks import load_focus

DUP_OVERLAP = 0.7          # 두 장의 보이는 부분이 이보다 많이 겹치면 같은 그림으로 본다
HEAD_PX, CAPTION_MARGIN_PCT = 72, 7   # variations.style_template 의 기본값
SUFFIX = "__plan"
MIN_FACT_MATCH = 2
LOOK_PROBE, SHORT, SKEW = 0.77, 0.5, 40

Window = tuple[int, int, int, int]   # 스크린샷 원본 px


def strip_focus(shots: Sequence[Path], folder: Path) -> list[Path]:
    """초점 사이드카(JSON) 없이 스크린샷만 복사한다. 렌더러가 초점을 맞추느라 크롭을 다시 옮겨
    글자를 자르는 것을 막는다. 초점은 이 층이 크롭을 고를 때 쓴다."""
    folder.mkdir(parents=True, exist_ok=True)
    return [Path(shutil.copyfile(p, folder / p.name)) for p in shots]


def _names(value) -> list[str]:
    return [] if value is None else [value] if isinstance(value, str) else list(value)


def _stems(text: str) -> set[str]:
    return {w[:2] for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", text)}


def matching_fact(slide: Mapping, facts: Sequence[Fact]) -> Fact | None:
    """장의 문구와 낱말(앞 두 글자)이 가장 많이 겹치는 사실. 겹침이 적으면 None."""
    words = _stems(re.sub(r"\{\{.+?\}\}|\[\[|\]\]", " ", f"{slide['headline']} {slide.get('body') or ''}"))
    best = max(facts, key=lambda f: len(words & _stems(f.text)), default=None)
    return best if best and len(words & _stems(best.text)) >= MIN_FACT_MATCH else None


def shot_choices(slide: Mapping, screens: Mapping, facts: Sequence[Fact]) -> list[int]:
    """이 장에 쓸 수 있는 스크린샷. 모델이 여러 개를 골랐으면 문구와 맞는 사실의 화면이 먼저, 나머지는 고른 순서."""
    fact = matching_fact(slide, facts)
    picked = [screens[n]["shot"] for n in [*_names(slide["screen"]), *_names(slide.get("with"))]]
    match = [screens[fact.screen]["shot"]] if fact else []
    return list(dict.fromkeys([*(m for m in match if m in picked), *picked, *match]))


def _need(style: Mapping, aspect: str, width: int) -> int:
    """카드가 화면 영역을 채우려면 필요한 원본 높이 (px)."""
    canvas_h, cap = (1920, 30) if aspect == "9:16" else (1080, float(style.get("cap_area", 34)))
    area_h = canvas_h * (1 - cap / 100)
    card_w = 994 * float(style.get("max_w", 0.9))
    if style.get("arrange") == "stack":
        card_w -= 994 * float(style["stack"].get("dx_pct", 10)) / 100
    if style.get("fit") == "contain":
        return round((area_h - 43) / 0.64)   # 배율 0.64: 잘라 채우는 스타일과 비슷한 글자 크기
    return round(area_h * width / card_w)


def windows(path: str, style: Mapping, aspect: str, card_bg: str = "#FFFFFF") -> list[Window]:
    """한 스크린샷에서 쓸 수 있는 크롭 후보."""
    w, h = Image.open(path).size
    # 고급형은 좁힌 뒤에 실제로 보일 높이로 좌우를 잰다 (안 보일 아래쪽 버튼 때문에 한쪽만 좁혀지는 것을 막는다)
    probes = [_need(style, aspect, x) for x in ((round(w * LOOK_PROBE), w) if style.get("look") else (w,))]
    out = []
    for y, need in ((y, n) for y in clean_starts(path, 0, w) for n in probes):
        x0, x1 = side_crop(path, y, min(h, y + need), card_bg)
        if style.get("look") and abs(x0 - (w - x1)) > SKEW:      # 한쪽을 더 좁히면 화면이 치우쳐 보인다
            x0, x1 = 0, w
        for top in ([y] if (x0, x1) == (0, w) else [t for t in clean_starts(path, x0, x1) if abs(t - y) < 200]):
            n = _need(style, aspect, x1 - x0)
            end = min(h, top + n)
            out.append((x0, top, x1, clean_end(path, x0, x1, end, top + n * 2 // 3) if style.get("fit") == "contain" else end))
    return list(dict.fromkeys(out))


def overlap(a: Window, b: Window) -> float:
    """보이는 세로 구간이 겹치는 비율 (작은 쪽 기준)."""
    return max(0, min(a[3], b[3]) - max(a[1], b[1])) / max(1, min(a[3] - a[1], b[3] - b[1]))


def _entry(shot: int, win: Window, size: tuple[int, int]) -> dict:
    w, h = size
    return {"shot": shot, "crop": [win[0] / w, win[1] / h, win[2] / w, win[3] / h]}


def _hint(slide: Mapping, screens: Mapping, shot: int, height: int) -> float | None:
    """모델이 좁은 영역을 콕 집었으면 그 가운데 y (px)."""
    crops = [screens[n].get("crop") for n in _names(slide["screen"]) if screens[n]["shot"] == shot]
    return next(((c[1] + c[3]) / 2 * height for c in crops if c and c[3] - c[1] < 0.35), None)


def _focus_part(path: str, win: Window) -> float:
    """핵심 위젯(통합 테스트가 남긴 초점)이 창에 들어온 비율."""
    f = load_focus(path)
    return 0.0 if not f else max(0, min(f[3], win[3]) - max(f[1], win[1])) / max(1, min(f[3] - f[1], win[3] - win[1]))


def _look_faults(style: Mapping, aspect: str, path: str, win: Window, reused: bool) -> tuple[int, bool]:
    """고급형에서만 보는 흠: (처음 쓰는 화면인데 핵심 위젯이 안 보임 + 기기를 절반도 못 채움 + 위쪽이 빔, 항목 중간부터 시작함)."""
    if not style.get("look"):
        return 0, False
    hidden = not reused and load_focus(path) is not None and _focus_part(path, win) < 0.5
    short = win[3] - win[1] < SHORT * _need(style, aspect, win[2] - win[0])
    return hidden + 2 * short + blank_top(path, win), not starts_item(path, win[1])


def _with_screens(slide: Mapping, front: str, back: str | None) -> dict:
    base = {k: v for k, v in slide.items() if k != "with"}
    return {**base, "screen": front, **({"with": [back]} if back else {})}


def _whole_pages(slides: Sequence[Mapping], app: Mapping, facts: Sequence[Fact]) -> tuple[dict, ...]:
    """PC 화면 스타일: 화면을 자르지 않고 통째로 쓴다. 앞 장에서 쓰지 않은 화면을 먼저 고른다."""
    names = {e["shot"]: n for n, e in reversed(list(app["screens"].items()))}
    used: list[int] = []
    for slide in slides:
        choices = shot_choices(slide, app["screens"], facts)
        used.append(next((c for c in choices if c not in used), choices[0]))
    return tuple(_with_screens(s, names[c], None) for s, c in zip(slides, used))


def normalize(slides: Sequence[Mapping], app: Mapping, facts: Sequence[Fact], shots: Sequence[Path],
              plain: Sequence[Path], style: Mapping, aspect: str = "1:1") -> tuple[tuple[dict, ...], dict, dict]:
    """(정리한 장들, 크롭을 더한 앱 프로필, 글자 크기를 맞춘 스타일). shots 는 초점 정보가 있는 원본, plain 은 strip_focus 사본."""
    app = {**app, "font": style.get("font", app["font"])}
    size, width = int(style.get("h_px", HEAD_PX)), round(1080 * (1 - 2 * CAPTION_MARGIN_PCT / 100))
    shaped = [shape_slide(s, app["name"], width, size, app["font"]) for s in slides]
    # 쪽 번호(위 6%)는 제목(위 8%)과 겹치므로 끈다
    style = {**style, "page": False, "settle_caption": True, "h_px": fit_size([s["headline"] for s in shaped], app["name"], width, size, app["font"])}
    if style.get("visual") != "screen":
        return tuple(shaped), dict(app), style
    if (style.get("look") or {}).get("screen", {}).get("web"):
        return _whole_pages(shaped, app, facts), dict(app), style
    screens = dict(app["screens"])
    sizes = [Image.open(p).size for p in plain]
    stacked = style.get("arrange") == "stack"
    used: list[tuple[int, Window]] = []
    done: list[dict] = []

    def warnings_of(i: int, slide: Mapping, extra: Mapping) -> int:
        trial = [*done, slide, *({**s, "screen": slide["screen"]} for s in shaped[i + 1:])]
        trial = [{k: v for k, v in s.items() if k != "with" or s is slide or s in done} for s in trial]
        preset = style_preset("plan", trial, {**app, "screens": {**screens, **extra}}, style)
        return len(measure_slide(vertical(preset) if aspect == "9:16" else preset, i, plain)["warnings"])

    def back_entry(slide: Mapping, shot: int) -> dict | None:
        others = [s for s in dict.fromkeys([*shot_choices(slide, app["screens"], facts),
                                            *(e["shot"] for e in app["screens"].values())]) if s != shot]
        return _entry(others[0], windows(str(plain[others[0]]), style, aspect)[0], sizes[others[0]]) if others else None

    for i, slide in enumerate(shaped):
        front, back = f"slide{i}{SUFFIX}", f"slide{i}_back{SUFFIX}"
        best = None
        for rank, shot in enumerate(shot_choices(slide, screens, facts)):
            behind = back_entry(slide, shot) if stacked else None      # 겹치면 배치가 달라지므로 뒤 카드까지 놓고 잰다
            hint = _hint(slide, screens, shot, sizes[shot][1])
            for win in windows(str(plain[shot]), style, aspect):
                seen = max((overlap(win, u) for s, u in used if s == shot), default=0.0)
                entry = _entry(shot, win, sizes[shot])
                warns = warnings_of(i, _with_screens(slide, front, back if behind else None),
                                    {front: entry, **({back: behind} if behind else {})})
                lost, torn = _look_faults(style, aspect, str(shots[shot]), win, any(s == shot for s, _ in used))
                score = (rank, warns + (seen > DUP_OVERLAP) + lost + torn, warns, torn,
                         hint is not None and not win[1] <= hint <= win[3],
                         -round(_focus_part(str(shots[shot]), win), 1), round(seen, 2), win[1])
                if best is None or score < best[0]:
                    best = (score, shot, win, entry, behind)
        _, shot, win, entry, behind = best
        screens.update({front: entry, **({back: behind} if behind else {})})
        used.append((shot, win))
        done.append(_with_screens(slide, front, back if behind else None))
    return tuple(done), {**app, "screens": screens}, style
