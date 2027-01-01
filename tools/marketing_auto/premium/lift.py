"""화면에서 들어 올릴 한 덩어리 고르기 (이미지 읽기 외에는 순수 함수, 결과 캐시).

가로 구분선(없으면 넓은 빈틈)을 경계로 나눈 덩어리 중 내용이 가장 많은 것을 고르고, 앱 화면 속 카드면 그 카드
폭으로 좁힌다. 글자를 가로지르는 자리에서는 자르지 않으며, 깨끗한 덩어리가 없으면 아무것도 들어 올리지 않는다.
"""
from __future__ import annotations

from functools import lru_cache

from PIL import Image, ImageChops

GAP = 84                 # 이만큼(원본 px) 빈 줄이 이어지면 덩어리의 경계
EDGE, LINE = 35, 5       # 획 / 구분선으로 보는 밝기 차
LINE_SPAN = 0.55         # 구분선이 차지해야 하는 가로 비율
MIN_H, MAX_H = 150, 620  # 들어 올릴 덩어리의 높이 (원본 px)
MIN_INK = 400
BLANK = 0.25
AIR = 52                 # 글자 위아래에 남기는 여백
INSET = 12               # 경계선이 카드에 묻어 나오지 않게 안쪽으로 들이는 폭
BELOW = 260              # 보이는 부분 아래로 더 찾아보는 범위
LISTED = 4               # 구분선이 이만큼 있어야 항목이 이어지는 화면으로 본다
NEAR = 90                # 자른 자리에서 이 안에 경계가 있으면 항목의 처음으로 본다
SAME = 5                 # 같은 바탕으로 보는 채널 차
DIMMED = 150             # 바탕이 이보다 어두우면 다른 창에 덮인 부분으로 본다
MIN_W = 0.5              # 덩어리의 최소 폭 (보이는 폭 대비)
Box = tuple[int, int, int, int]


@lru_cache(maxsize=32)
def _image(path: str) -> Image.Image:
    return Image.open(path).convert("RGB")


@lru_cache(maxsize=128)
def _profile(path: str, box: Box) -> tuple[tuple[int, ...], tuple[bool, ...]]:
    """(줄마다 획 점의 수, 줄마다 가로 구분선인가)."""
    g = _image(path).crop(box).convert("L")
    ink = ImageChops.difference(g, ImageChops.offset(g, 3, 0)).point(lambda v: 255 if v > EDGE else 0)
    down = ImageChops.difference(g, ImageChops.offset(g, 0, 4)).point(lambda v: 255 if v > LINE else 0)
    w, strokes, rules = g.width, ink.tobytes(), down.tobytes()
    rows = range(g.height)
    return (tuple(strokes.count(255, y * w, (y + 1) * w) for y in rows),
            tuple(y >= 4 and rules.count(255, y * w, (y + 1) * w) >= w * LINE_SPAN for y in rows))


Cut = tuple[int, int, bool]


def cuts(ink: tuple[int, ...], lines: tuple[bool, ...]) -> list[Cut]:
    """덩어리의 경계가 될 (첫 줄, 마지막 줄, 구분선인가). 빈틈 안에 구분선이 있으면 그 선들, 없으면 넓은 빈틈의 가운데."""
    out, start = [(0, 0, False)], 0
    for y in range(len(ink) + 1):
        if y < len(ink) and ink[y] < 4:
            continue
        rules = [r for r in range(start, y) if lines[r]]
        heads, tails = ([r for r in rules if r + k not in rules] for k in (-1, 1))      # 두꺼운 선은 하나로 묶는다
        mid = (start + y) // 2
        out += [(a, b, True) for a, b in zip(heads, tails)] or ([(mid, mid, False)] if y - start >= GAP else [])
        start = y + 1
    return [*out, (len(ink), len(ink), True)] if out[-1][1] < len(ink) else out


def _flat_width(img: Image.Image, box: Box) -> tuple[int, int]:
    """윗줄과 아랫줄이 가운데와 같은 색으로 이어지는 가로 범위. 화면 속 카드의 폭이 된다."""
    mid = (box[0] + box[2]) // 2

    def reach(y: int, step: int) -> int:
        here, x = img.getpixel((mid, y)), mid
        while box[0] <= x + step < box[2] and max(abs(a - b) for a, b in zip(img.getpixel((x + step, y)), here)) <= SAME:
            x += step
        return x
    return max(reach(box[1], -2), reach(box[3] - 1, -2)), min(reach(box[1], 2), reach(box[3] - 1, 2))


def _cuts_text(path: str, part: Box) -> bool:
    """좌우 가장자리에 글자가 걸리는가."""
    return any(sum(_profile(path, (x, part[1], x + 10, part[3]))[0]) > 0 for x in (part[0] + 2, part[2] - 12))


@lru_cache(maxsize=256)
def pick(path: str, box: Box) -> Box | None:
    """들어 올릴 사각형 (원본 px). 마땅한 덩어리가 없으면 None."""
    img = _image(path)
    ink, lines = _profile(path, (box[0], box[1], box[2], min(img.height, box[3] + BELOW)))
    marks = cuts(ink, lines)
    found = []
    for group in ([m for m in marks if m[2] or m is marks[0]], marks):
        for (_, a, _), (b, _, _) in zip(group, group[1:]):
            if not MIN_H <= b - a <= MAX_H or sum(ink[a:b]) < MIN_INK or (a + b) / 2 > box[3] - box[1]:
                continue
            busy = [y for y in range(a + INSET, b - INSET) if ink[y] >= 4]
            if not busy:
                continue
            part = (box[0], box[1] + max(a + INSET, busy[0] - AIR), box[2], box[1] + min(b - INSET, busy[-1] + AIR))
            x0, x1 = _flat_width(img, part)
            if max(img.getpixel(((x0 + x1) // 2, part[1]))) < DIMMED:
                continue
            if x1 - x0 >= MIN_W * (box[2] - box[0]) and not _cuts_text(path, (x0, part[1], x1, part[3])):
                found.append((sum(ink[a:b]), -a, (x0, part[1], x1, part[3])))
    return max(found)[2] if found else None


def starts_item(path: str, y: int) -> bool:
    """화면을 y 에서 자르면 한 항목의 처음부터 보이는가 (제목 없이 본문부터 시작하지 않는가)."""
    if y == 0:
        return True
    img = _image(path)
    ink, lines = _profile(path, (0, 0, img.width, img.height))
    ruled = [m for m in cuts(ink, lines) if m[2]]
    if len(ruled) < LISTED:      # 지도나 카드 한 장처럼 항목이 나뉘지 않는 화면
        return True
    following = next((r for r in range(y, len(ink)) if ink[r] >= 4), len(ink))
    return any(y - NEAR <= m[1] <= following for m in ruled)


def blank_top(path: str, box: Box) -> bool:
    """잘라 낸 화면의 위쪽 1/4 이상이 비어 있는가."""
    ink, _ = _profile(path, box)
    return next((y for y, n in enumerate(ink) if n >= 4), len(ink)) > len(ink) * BLANK


def quiet_rows(path: str, box: Box) -> tuple[bool, ...]:
    """box 의 줄마다 글자가 없는가."""
    return tuple(n < 4 for n in _profile(path, box)[0])
