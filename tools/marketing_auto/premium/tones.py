"""브랜드 색 하나에서 배경, 글자, 기기 색을 만든다 (순수 함수).

밝기를 사람 눈에 맞춘 OKLCH 로 다뤄, 노랑·주황·남색 어느 브랜드든 같은 밝기 단계가 나온다.
변환식: https://bottosson.github.io/posts/oklab/ (공개 도메인)
"""
from __future__ import annotations

import math
from typing import Mapping

Lch = tuple[float, float, float]      # 밝기 0~1, 채도, 색상각(도)


def _linear(v: float) -> float:
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _gamma(v: float) -> float:
    return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


def to_lch(color: str) -> Lch:
    r, g, b = (_linear(int(color.lstrip("#")[i:i + 2], 16) / 255) for i in (0, 2, 4))
    l, m, s = (math.cbrt(x) for x in (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b,
                                      0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b,
                                      0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b))
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    bb = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, math.hypot(a, bb), math.degrees(math.atan2(bb, a)) % 360)


def _rgb(lch: Lch) -> tuple[float, float, float]:
    light, chroma, hue = lch
    a, b = chroma * math.cos(math.radians(hue)), chroma * math.sin(math.radians(hue))
    l, m, s = ((light + 0.3963377774 * a + 0.2158037573 * b) ** 3, (light - 0.1055613458 * a - 0.0638541728 * b) ** 3,
               (light - 0.0894841775 * a - 1.2914855480 * b) ** 3)
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def to_hex(lch: Lch) -> str:
    """화면에 낼 수 없는 색이면 밝기와 색상을 지키고 채도만 낮춘다."""
    light, chroma, hue = lch
    steps = (chroma * k / 20 for k in range(20, -1, -1))
    rgb = next((c for c in (_rgb((light, s, hue)) for s in steps) if all(-1e-3 <= v <= 1.001 for v in c)), (light ** 3,) * 3)
    return "#" + "".join(f"{round(255 * _gamma(min(1.0, max(0.0, v)))):02X}" for v in rgb)


def tone(primary: str, light: float, chroma: float, shift: float = 0.0) -> str:
    """primary 와 같은 색상에서 밝기와 채도만 정한 색. 무채색 브랜드면 채도를 만들지 않는다."""
    _, c, hue = to_lch(primary)
    return to_hex((light, chroma if c > 0.02 else 0.0, (hue + shift) % 360))


def deep_shift(primary: str) -> float:
    """노랑 계열은 어두워지면 녹색으로 보이므로 주황 쪽으로 돌린다."""
    return -28.0 if 70 <= to_lch(primary)[2] <= 115 else 0.0


def light_tones(primary: str) -> Mapping[str, str]:
    """밝은 배경용 한 벌. 물결은 브랜드 색에 가까운 진한 색(peak)까지 세 단계로 짙어진다."""
    d, (light, chroma, _) = deep_shift(primary), to_lch(primary)
    peak, full = min(0.85, max(0.72, light)), max(0.13, chroma * 0.92)
    step = lambda k: tone(primary, 0.965 + (peak - 0.965) * k, full * k)  # noqa: E731
    return {"base": tone(primary, 0.975, 0.014), "near": step(0.42), "warm": tone(primary, 0.935, 0.045, -28),
            "cool": tone(primary, 0.945, 0.042, 24), "wave1": step(0.40), "wave2": step(0.68), "wave3": step(1.0),
            "ink": tone(primary, 0.22, 0.03, d), "sub": tone(primary, 0.44, 0.03, d),
            "accent": tone(primary, 0.55, 0.16, d), "shadow": tone(primary, 0.30, 0.07, d), "line": tone(primary, 0.80, 0.02)}


def paper_tones(primary: str) -> Mapping[str, str]:
    """종이 느낌의 거의 무채색 한 벌. 브랜드 색은 숫자와 강조에만 남는다."""
    d = deep_shift(primary)
    return {"base": tone(primary, 0.955, 0.010), "ink": tone(primary, 0.20, 0.012, d), "sub": tone(primary, 0.45, 0.014, d),
            "accent": tone(primary, 0.52, 0.16, d), "line": tone(primary, 0.78, 0.014), "numeral": tone(primary, 0.80, 0.09, d / 2),
            "shadow": tone(primary, 0.30, 0.02, d)}


def solid_tones(primary: str) -> Mapping[str, str]:
    """브랜드 색을 바탕 전체에 쓰는 한 벌. 글자는 바탕 밝기에 따라 어둡거나 밝다."""
    light, c, _ = to_lch(primary)
    d = deep_shift(primary)
    dark = light < 0.6
    return {"base": primary, "disc": tone(primary, light + (0.06 if dark else 0.035), c * (1.0 if dark else 0.85)),
            "ink": "#FFFFFF" if dark else tone(primary, 0.19, 0.03, d),
            "sub": tone(primary, 0.88, 0.03) if dark else tone(primary, 0.30, 0.045, d),
            "accent": tone(primary, 0.84, 0.10) if dark else tone(primary, 0.42, 0.13, d - 12),
            "shadow": tone(primary, 0.12 if dark else 0.34, 0.06, d)}


def night_tones(primary: str) -> Mapping[str, str]:
    """거의 검은 바탕과 브랜드 색 빛."""
    d = deep_shift(primary)
    return {"base": tone(primary, 0.15, 0.006), "top": tone(primary, 0.22, 0.012), "glow": tone(primary, 0.62, 0.15, d),
            "glow2": tone(primary, 0.45, 0.12, d - 20), "ink": "#FAFAFA", "sub": tone(primary, 0.74, 0.012),
            "accent": tone(primary, 0.83, 0.14), "shadow": "#000000", "rim": tone(primary, 0.86, 0.09)}
