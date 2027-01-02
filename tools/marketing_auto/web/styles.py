"""PC 화면을 담는 스타일 (정적 데이터). 웹 서비스에만 쓴다.

look.web 이 배치를 정하고(browser.py 의 LAYOUTS), 배경과 캡션은 고급형과 같은 것을 쓴다.
9:16 은 세로가 남으므로 어느 스타일이든 PC 아래에 휴대폰을 함께 둔다.
"""
from __future__ import annotations

from types import MappingProxyType

from marketing_auto.premium.styles import SANS

_COMMON = dict(visual="screen", fit="crop_top", palette="paper", font=SANS, cap_area=39.7, min_visible=0, h_px=80)


def _caption(weight: int, plain: int | None = None) -> dict:
    return dict(top=10.8, tall_top=11.5, gap=14, weight=weight, plain_weight=plain or weight, line=1.24, tracking=-0.025)


_LIGHT = dict(bar="#F1F1F4", pill="#FFFFFF", pill_ink="#55565E", edge="#D5D6DC", radius=22, phone_frame="#17181C", phone_edge="#4A4C54")
_DARK = dict(bar="#1B1C21", pill="#2B2D34", pill_ink="#C9CAD2", edge="#4B4D57", radius=22, phone_frame="#08090B", phone_edge="#5A5D68")

WEB_STYLES = MappingProxyType({
    # 이어지는 물결 위에 브라우저 창 하나. PC 화면이 가장 크게 보인다
    "web_window": dict(_COMMON, align="center", look=dict(
        tones="light", backdrop="flow", ground="near", caption=_caption(800),
        screen=dict(_LIGHT, web="window", shadows=((0, 34, 46, 0.26), (0, 8, 12, 0.14))))),
    # 브랜드 색 바탕에 PC 와 휴대폰을 함께. 같은 화면이 두 기기에서 열리는 것을 보여 준다
    "web_duo": dict(_COMMON, align="center", h_px=84, look=dict(
        tones="solid", backdrop="discs", ground="base", caption=dict(_caption(900), tracking=-0.03, line=1.20),
        screen=dict(_LIGHT, web="duo", shadows=((0, 30, 44, 0.34),)))),
    # 네 장 모두 각도가 다른 두께 있는 창
    "web_studio3d": dict(_COMMON, h_px=82, look=dict(
        tones="light", backdrop="studio", ground="near", caption=_caption(800, 500),
        screen=dict(_LIGHT, web="tilt", depth=26, side=("#8D8F99", "#FFFFFF"), shadows=((50, 76, 54, 0.32), (14, 22, 16, 0.24)),
                    poses=((-24, 12, 5), (22, 10, -4), (-20, 16, 4), (24, 8, -5))))),
    # 어두운 바탕에 이어지는 빛, PC 와 휴대폰
    "web_night": dict(_COMMON, look=dict(
        tones="night", backdrop="night", ground="top", caption=_caption(700),
        screen=dict(_DARK, web="duo", shadows=((0, 0, 70, 0.60), (0, 30, 40, 0.60))))),
})
