"""크롭 제안. template/__main__.py 의 suggest-crop 분기와 같은 규칙 (R2)."""
from __future__ import annotations

from typing import Sequence

import marketing_auto.bridge  # noqa: F401  (sys.path 설정)
from marketing_auto.bridge import content_bbox_crop, suggest_crop


def suggest_for(img, crop: Sequence[float] | None) -> list[float]:
    """크롭이 전체 높이면 내용 영역, 아니면 높이를 유지하고 위치만 옮긴 크롭을 돌려준다."""
    x0, y0, x1, y1 = crop or [0, 0, 1, 1]
    h = round(y1 - y0, 2)
    if h >= 1.0:
        return content_bbox_crop(img)
    return suggest_crop(img, h, current_y0=y0)
