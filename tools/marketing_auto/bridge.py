"""기존 마케팅 렌더러(tools/marketing) 연결.

import 시 tools/marketing 을 sys.path 맨 앞에 넣고, 재사용할 심볼만 다시 내보낸다.
tools/marketing 은 읽기 전용이며 이 패키지는 그것을 수정하지 않는다.
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import MappingProxyType

AUTO_DIR = Path(__file__).resolve().parent
WORK_DIR = AUTO_DIR / "work"
OUT_DIR = AUTO_DIR / "out"
_MARKETING = AUTO_DIR.parent / "marketing"

if str(_MARKETING) not in sys.path:
    sys.path.insert(0, str(_MARKETING))

from audit import kind  # noqa: E402
from common.envfile import merge_sources, parse_env  # noqa: E402
from template.checks import content_bbox_crop, suggest_crop  # noqa: E402
from template import render as _render  # noqa: E402
from template.render import render_to_files  # noqa: E402
from template.video import Motion, render_video  # noqa: E402
from template.layers import RENDERERS  # noqa: E402
import variations  # noqa: E402
from variations import MARKETING_DIR, default_copy, shots_of  # noqa: E402
import video  # noqa: E402
from marketing_auto.premium import PREMIUM_STYLES, dress, register, tall  # noqa: E402
from marketing_auto.web import browser, sites  # noqa: E402
from marketing_auto.web.styles import WEB_STYLES  # noqa: E402

STYLES = MappingProxyType({**variations.STYLES, **PREMIUM_STYLES, **WEB_STYLES})
register(RENDERERS)


def load_app(app_id: str) -> dict:
    """앱 프로필(tools/marketing/apps) 또는 웹 서비스 프로필(sites/<id>)."""
    if not sites.is_site(app_id):
        return variations.load_app(app_id)
    folder = sites.site_dir(app_id)
    return sites.with_paths(variations.load_app(str(folder / "profile.yaml")), folder)


def measure_slide(preset: dict, index: int, shots: list) -> dict:
    """기존 측정. PC 화면 스타일은 캡션만 기존 규칙으로 재고 화면은 browser.measure 로 잰다."""
    if not browser.web_layer(preset):
        return _render.measure_slide(preset, index, shots)
    rest = _render.measure_slide({**preset, "layers": [l for l in preset["layers"] if l["type"] != "screen"]}, index, shots)
    web = browser.measure(preset, index, shots)
    return {**rest, "metrics": {**rest["metrics"], **web["metrics"]}, "warnings": [*rest["warnings"], *web["warnings"]]}


def style_preset(vid: str, copy: list, app: dict, style: dict) -> dict:
    """기존 프리셋 합성 + 고급형 스타일(look)이면 모양 입히기."""
    return dress(variations.style_preset(vid, copy, app, style), app, style)


def vertical(preset: dict) -> dict:
    return tall(video.vertical(preset))


def motion_for(preset: dict) -> Motion:
    """고급형은 기기가 아래 끝에 닿아 있어, 위로 흐르면 그 밑으로 배경이 비친다. 그래서 등장 뒤에는 멈춰 둔다."""
    return Motion(drift_px=0) if "tall" in preset else Motion()


__all__ = [
    "AUTO_DIR", "WORK_DIR", "OUT_DIR", "MARKETING_DIR", "STYLES", "PREMIUM_STYLES", "WEB_STYLES",
    "measure_slide", "render_to_files", "render_video", "Motion",
    "content_bbox_crop", "suggest_crop", "style_preset", "load_app", "shots_of",
    "default_copy", "vertical", "motion_for", "kind", "parse_env", "merge_sources",
]
