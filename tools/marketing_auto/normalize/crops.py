"""스크린샷에서 '깨끗한 자리' 찾기. 이미지 읽기 외에는 순수 함수이고 결과는 캐시한다.

획(ink) = 가로로 밝기가 급히 변하는 점. 위아래로 길게 이어지는 세로 테두리는 뺀다.
획이 없는 줄이 이어지는 구간에서 크롭을 시작하면 글자나 아이콘이 잘리지 않는다.
"""
from __future__ import annotations

from functools import lru_cache

from PIL import Image, ImageChops, ImageFilter

import marketing_auto.bridge  # noqa: F401  (sys.path 설정)
from template.checks import CONTENT_TILE_PX, SIDE_MARGIN_MAX_PCT, side_bounds, side_margin_pct

EDGE_LEVEL = 35        # 3px 사이 밝기 차가 이보다 크면 획
BORDER_REACH = 60      # 위아래 이만큼 떨어져도 같은 열에 있으면 세로 테두리
MIN_QUIET = 16         # 획 없는 줄이 이만큼 이어져야 자를 수 있다 (px)
TOP_PAD = 48           # 내용 위 여백 (px)
STRIP_FRAC = 0.035     # 자른 자리 아래 이 안에서 바탕색이 바뀌면 얇은 띠가 남는다
COLOR_DIFF = 24
SIDE_PAD = 24
MIN_PAD = 20            # 내용 위에 최소한 남기는 여백 (px)
LONG_QUIET = 200        # 이보다 긴 빈 구간에서는 더 위에서 시작하는 자리도 후보로 둔다
MIN_WIDTH_FRAC = 0.6   # 이보다 좁으면 카드가 아니라 빈 바탕으로 본다


@lru_cache(maxsize=64)
def _ink(path: str) -> Image.Image:
    g = Image.open(path).convert("L")
    edge = ImageChops.difference(g, ImageChops.offset(g, 3, 0)).point(lambda v: 255 if v > EDGE_LEVEL else 0)
    border = ImageChops.darker(ImageChops.offset(edge, 0, BORDER_REACH), ImageChops.offset(edge, 0, -BORDER_REACH))
    return ImageChops.subtract(edge, border.filter(ImageFilter.MaxFilter(7)))


@lru_cache(maxsize=256)
def _rows(path: str, x0: int, x1: int) -> tuple[bool, ...]:
    """줄마다 획이 있는가."""
    strip = _ink(path).crop((x0, 0, x1, _ink(path).height))
    w = strip.width
    data = strip.tobytes()
    return tuple(data.count(255, y * w, (y + 1) * w) >= 4 for y in range(strip.height))


def _color(path: str, x: int, y: int) -> tuple[int, int, int]:
    im = _rgb(path)
    return im.getpixel((min(im.width - 1, x), max(0, min(im.height - 1, y))))


@lru_cache(maxsize=64)
def _rgb(path: str) -> Image.Image:
    return Image.open(path).convert("RGB")


def _differs(a, b, level: int = COLOR_DIFF) -> bool:
    return max(abs(p - q) for p, q in zip(a, b)) > level


def leaves_strip(path: str, x: int, y: int) -> bool:
    """y 에서 자르면 위쪽에 얇은 색 띠(예: 앱바 아랫부분)가 남는가."""
    h = _rgb(path).height
    here = _color(path, x + 8, y)
    return any(_differs(here, _color(path, x + 8, y + d)) for d in range(8, int(h * STRIP_FRAC), 8))


@lru_cache(maxsize=256)
def clean_starts(path: str, x0: int, x1: int) -> tuple[int, ...]:
    """크롭을 시작해도 되는 y (px). 화면 맨 위(0)는 항상 들어간다."""
    rows = _rows(path, x0, x1)
    out, run = [0], 0
    for y, busy in enumerate(rows):
        if not busy:
            run += 1
            continue
        if run >= MIN_QUIET and y - run > 0:
            top = y - min(TOP_PAD, run // 2)
            # 띠가 남으면 띠가 끝나는 곳까지 내려 본다 (내용 시작 전까지만)
            ok = next((t for t in range(top, y - min(MIN_PAD, run // 2) + 1, 4) if not leaves_strip(path, x0, t)), None)
            above = [t for t in range(y - LONG_QUIET, y - run, -LONG_QUIET) if not leaves_strip(path, x0, t)]
            out += [*reversed(above[:3]), *([ok] if ok is not None else [])]
        run = 0
    return tuple(dict.fromkeys(out))


@lru_cache(maxsize=256)
def clean_end(path: str, x0: int, x1: int, y: int, floor: int) -> int:
    """y 이하이면서 floor 보다 큰, 획 없는 구간의 한가운데. 없으면 y."""
    rows = _rows(path, x0, x1)
    if y >= len(rows):
        return len(rows)
    end = y
    while end > floor:
        if not rows[end]:
            top = end
            while top > floor and not rows[top - 1]:
                top -= 1
            if end - top >= MIN_QUIET:
                return (top + end) // 2 if end == y else end - (end - top) // 2
            end = top
        end -= 1
    return y


def _ink_span(path: str, x0: int, x1: int, y0: int, y1: int) -> tuple[int, int]:
    """[x0, x1] 안에서 획이 있는 가로 범위. 없으면 가운데 한 점."""
    box = _ink(path).crop((x0, y0, x1, y1)).getbbox()
    return (x0 + box[0], x0 + box[2]) if box else ((x0 + x1) // 2,) * 2


@lru_cache(maxsize=512)
def side_crop(path: str, y0: int, y1: int, card_bg: str) -> tuple[int, int]:
    """앱 화면 안에 또 카드가 있어 좌우 여백이 크면 그 카드 안쪽으로 좁힌 x 범위, 아니면 전체 폭."""
    w = _rgb(path).width
    box = (0, y0, w, y1)
    if side_margin_pct(path, box, card_bg) <= SIDE_MARGIN_MAX_PCT:
        return 0, w
    a, b = side_bounds(path, box, card_bg, False)
    x0, x1 = (a + CONTENT_TILE_PX if a > 0 else 0), (b - CONTENT_TILE_PX if b < w else w)
    left, right = _ink_span(path, a, b, y0, y1)        # 글자를 옆에서 자르지 않게 넓힌다
    x0, x1 = max(0, min(x0, left - SIDE_PAD)), min(w, max(x1, right + SIDE_PAD))
    return (x0, x1) if x1 - x0 >= w * MIN_WIDTH_FRAC else (0, w)
