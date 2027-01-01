"""네 장이 한 폭으로 이어지는 배경. 모든 모양을 '몇 번째 장 + 장 안의 위치' 좌표로 계산하므로
i 번째 장의 오른쪽 끝과 i+1 번째 장의 왼쪽 끝이 같은 그림이다. 무작위 값을 쓰지 않아 항상 같은 결과가 나온다.
"""
from __future__ import annotations

import math
from typing import Callable, Mapping, Sequence

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from template.layers import hex_to_rgb

GRID = 8          # 부드러운 빛은 1/8 크기로 계산해 키운다
SS = 2            # 윤곽선은 2배로 그려 줄인다
Glow = tuple[float, float, float, str, float]   # 가로(장 단위), 세로(높이 비율), 반지름(장 너비 단위), 색, 세기


def soft_light(size: tuple[int, int], index: int, base: str, glows: Sequence[Glow]) -> Image.Image:
    """바탕색 위에 둥근 빛을 겹친다."""
    w, h = size
    gw, gh = w // GRID + 1, h // GRID + 1
    lights = [(x, y * h / w, r, hex_to_rgb(c), a) for x, y, r, c, a in glows]
    start = hex_to_rgb(base)

    def pixel(px: int, py: int) -> tuple[float, ...]:
        gx, gy = index + px / (gw - 1), py / (gh - 1) * h / w
        color = start
        for x, y, r, c, a in lights:
            k = a * math.exp(-((gx - x) ** 2 + (gy - y) ** 2) / (r * r))
            color = tuple(p + (q - p) * k for p, q in zip(color, c))
        return color

    pixels = [pixel(x, y) for y in range(gh) for x in range(gw)]
    return Image.merge("RGB", [_dithered([p[c] for p in pixels], (gw, gh), size) for c in range(3)])


def _dithered(values: Sequence[float], grid: tuple[int, int], size: tuple[int, int]) -> Image.Image:
    """소수로 계산한 밝기를 키운 뒤 2x2 점 무늬로 반올림한다. 완만한 색 변화에 줄무늬가 생기지 않는다."""
    small = Image.new("F", grid)
    small.putdata(values)
    large = small.resize(size, Image.BICUBIC)
    out = large.point(lambda v: v * 1 + 0.125).convert("L")
    for offset, spot in ((0.375, (1, 1)), (0.625, (1, 0)), (0.875, (0, 1))):
        cell = Image.new("L", (2, 2), 0)
        cell.putpixel(spot, 255)
        row = Image.new("L", (size[0], 2))
        [row.paste(cell, (x, 0)) for x in range(0, size[0], 2)]
        mask = Image.new("L", size)
        [mask.paste(row, (0, y)) for y in range(0, size[1], 2)]
        out.paste(large.point(lambda v, o=offset: v * 1 + o).convert("L"), (0, 0), mask)
    return out


def _fill(img: Image.Image, color: str, opacity: float, draw: Callable[[ImageDraw.ImageDraw, float], None]) -> Image.Image:
    """2배 크기 마스크에 그린 모양을 색으로 칠한다."""
    mask = Image.new("L", (img.width * SS, img.height * SS), 0)
    draw(ImageDraw.Draw(mask), SS)
    mask = mask.resize(img.size, Image.LANCZOS).point(lambda v: round(v * opacity))
    return Image.composite(Image.new("RGB", img.size, hex_to_rgb(color)), img, mask)


def _wave(index: int, size: tuple[int, int], level: float, height: float, phase: float) -> list[tuple[float, float]]:
    """장 경계를 넘어 이어지는 물결의 윗선."""
    w, h = size
    curve = lambda g: math.sin(g * 2.1 + phase) + 0.45 * math.sin(g * 3.7 + phase * 1.7)  # noqa: E731
    return [(x, h * level + w * height * curve(index + x / w)) for x in range(0, w + 13, 12)]


def flow(size: tuple[int, int], index: int, count: int, t: Mapping[str, str]) -> Image.Image:
    """밝은 빛과 세 겹 물결."""
    glows = [(0.1, 0.05, 0.75, t["cool"], 0.9), (1.15, 0.30, 0.8, t["warm"], 0.8), (2.2, 0.05, 0.8, t["near"], 0.85),
             (3.2, 0.35, 0.8, t["cool"], 0.9), (4.0, 0.0, 0.7, t["warm"], 0.8)]
    img = soft_light(size, index, t["base"], glows)
    for level, height, phase, color, opacity in ((0.56, 0.085, 0.4, "wave1", 0.75), (0.70, 0.075, 2.3, "wave2", 0.80),
                                                 (0.85, 0.060, 4.0, "wave3", 0.85)):
        top = _wave(index, size, level, height, phase)
        img = _fill(img, t[color], opacity, lambda d, s, top=top: d.polygon(
            [(x * s, y * s) for x, y in [*top, (size[0] + 12, size[1]), (0, size[1])]], fill=255))
    return img


def paper(size: tuple[int, int], index: int, count: int, t: Mapping[str, str]) -> Image.Image:
    return Image.new("RGB", size, hex_to_rgb(t["base"]))


def studio(size: tuple[int, int], index: int, count: int, t: Mapping[str, str]) -> Image.Image:
    """왼쪽 위에서 빛이 드는 촬영장. 밝은 벽과 기기 뒤의 짙은 색 면."""
    glows = [*((i + 0.5, 0.72, 0.62, t["wave3"], 0.95) for i in range(count)), *((float(i), 0.95, 0.42, t["wave2"], 0.85) for i in range(count + 1)),
             (0.0, 0.0, 0.7, "#FFFFFF", 0.6), (2.0, 0.0, 0.9, "#FFFFFF", 0.5), (4.0, 0.0, 0.7, "#FFFFFF", 0.6)]
    return soft_light(size, index, t["near"], glows)


def discs(size: tuple[int, int], index: int, count: int, t: Mapping[str, str]) -> Image.Image:
    """단색 바탕과, 장 경계에 걸친 큰 원."""
    w, h = size
    img = Image.new("RGB", size, hex_to_rgb(t["base"]))
    for g, y, r in ((1.0, 0.72, 0.52), (2.0, 0.30, 0.36), (3.0, 0.78, 0.56)):
        cx = (g - index) * w
        img = _fill(img, t["disc"], 1.0, lambda d, s, c=cx, y=y, r=r: d.ellipse(
            ((c - r * w) * s, (y * h - r * w) * s, (c + r * w) * s, (y * h + r * w) * s), fill=255))
    return img


def night(size: tuple[int, int], index: int, count: int, t: Mapping[str, str]) -> Image.Image:
    """어두운 바탕 위로 네 장을 가로지르는 한 줄기 호와 그 아래 번지는 빛."""
    w, h = size
    radius, cx = 4.6 * w, (count / 2 - index) * w
    top = h * 0.60
    img = soft_light(size, index, t["base"], [*((i + 0.55, 0.78, 0.55, t["glow"], 0.55) for i in range(count)),
                                              *((float(i), 1.0, 0.45, t["glow2"], 0.45) for i in range(count + 1))])
    box = (cx - radius, top, cx + radius, top + 2 * radius)
    line = Image.new("L", size, 0)
    ImageDraw.Draw(line).ellipse(box, outline=255, width=7)
    inside = Image.new("L", size, 0)
    ImageDraw.Draw(inside).ellipse(box, fill=255)
    halo = ImageChops.multiply(line.filter(ImageFilter.GaussianBlur(60)).point(lambda v: min(255, v * 9)), inside)
    for mask in (halo.point(lambda v: round(v * 0.55)), line.filter(ImageFilter.GaussianBlur(7)).point(lambda v: round(v * 0.8)),
                 line.filter(ImageFilter.GaussianBlur(1.2)).point(lambda v: round(v * 0.75))):
        img = Image.composite(Image.new("RGB", size, hex_to_rgb(t["rim"])), img, mask)
    return img


BACKDROPS: Mapping[str, Callable] = {"flow": flow, "paper": paper, "studio": studio, "discs": discs, "night": night}
