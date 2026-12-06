"""기존 마케팅 렌더러(tools/marketing) 연결.

import 시 tools/marketing 을 sys.path 맨 앞에 넣고, 재사용할 심볼만 다시 내보낸다.
tools/marketing 은 읽기 전용이며 이 패키지는 그것을 수정하지 않는다.
"""
from __future__ import annotations

import sys
from pathlib import Path

AUTO_DIR = Path(__file__).resolve().parent
WORK_DIR = AUTO_DIR / "work"
OUT_DIR = AUTO_DIR / "out"
_MARKETING = AUTO_DIR.parent / "marketing"

if str(_MARKETING) not in sys.path:
    sys.path.insert(0, str(_MARKETING))

from audit import kind  # noqa: E402
from common.envfile import merge_sources, parse_env  # noqa: E402
from template.checks import content_bbox_crop, suggest_crop  # noqa: E402
from template.render import measure_slide, render_to_files  # noqa: E402
from template.video import Motion, render_video  # noqa: E402
from variations import (  # noqa: E402
    MARKETING_DIR, STYLES, default_copy, load_app, shots_of, style_preset,
)
from video import vertical  # noqa: E402

__all__ = [
    "AUTO_DIR", "WORK_DIR", "OUT_DIR", "MARKETING_DIR", "STYLES",
    "measure_slide", "render_to_files", "render_video", "Motion",
    "content_bbox_crop", "suggest_crop", "style_preset", "load_app", "shots_of",
    "default_copy", "vertical", "kind", "parse_env", "merge_sources",
]
