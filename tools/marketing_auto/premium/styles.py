"""고급형 스타일 정의 (정적 데이터). 이름 -> 스타일.

visual, fit, cap_area, max_w, min_visible, h_px, shifts, poses_by_slide 는 기존 STYLES 와 같은 뜻이라
정리(normalize), 자동 수정, 검사가 그대로 적용된다. look 이 있는 스타일만 premium 이 그린다.
"""
from __future__ import annotations

from pathlib import Path
from types import MappingProxyType

_FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
SANS = str(_FONTS / "PretendardVariable.ttf")      # SIL OFL 1.1, https://github.com/orioncactus/pretendard
SERIF = str(_FONTS / "Hahmlet.ttf")                # SIL OFL 1.1, https://github.com/hyper-type/hahmlet

_COMMON = dict(visual="screen", fit="crop_top", palette="paper", min_visible=60, font=SANS)


PREMIUM_STYLES = MappingProxyType({
    # 밝은 빛과 물결이 네 장을 지나가고, 흰 기기가 가운데 놓인다
    "premium_flow": dict(
        _COMMON, align="center", cap_area=39.7, max_w=0.80, h_px=80, look=dict(
            tones="light", backdrop="flow", ground="near",
            caption=dict(top=10.8, tall_top=11.5, gap=14, weight=800, plain_weight=800, line=1.24, tracking=-0.025),
            screen=dict(bezel=13, radius=62, frame="#FFFFFF", edge_tone="line", shadows=((0, 34, 46, 0.26), (0, 8, 12, 0.14))))),
    # 종이 위 명조 제목, 큰 숫자, 오른쪽 끝에 붙은 화면. 그림자와 색을 거의 쓰지 않는다
    "premium_editorial": dict(
        _COMMON, font=SERIF, cap_area=39.7, max_w=0.87, h_px=78, shifts=[10.0], look=dict(
            tones="paper", backdrop="paper", ground="base",
            caption=dict(top=12.4, tall_top=12.8, gap=8, weight=600, plain_weight=600, line=1.30, tracking=-0.045, rule="line"),
            screen=dict(bezel=2, radius=4, pad_top=0, frame_tone="line", edge_tone="line", shadows=((-10, 18, 40, 0.10),),
                        numeral=150, numeral_x=72, numeral_font=SERIF))),
    # 네 장 모두 각도가 다른 입체 기기. 빛은 항상 왼쪽 위에서 온다
    "premium_studio3d": dict(
        _COMMON, cap_area=39.7, max_w=0.76, h_px=82, shifts=[5, -4, 4, -3],
        poses_by_slide=[[dict(yaw=-28, pitch=14, roll=7)], [dict(yaw=26, pitch=12, roll=-6)],
                        [dict(yaw=-34, pitch=6, roll=3)], [dict(yaw=20, pitch=20, roll=-10)]],
        look=dict(
            tones="light", backdrop="studio", ground="near",
            caption=dict(top=10.8, tall_top=11.5, gap=14, weight=800, plain_weight=500, line=1.24, tracking=-0.025),
            screen=dict(bezel=15, radius=70, depth=46, frame="#15161A", edge="#3A3C43", side=("#2A2C32", "#F4F5F8"), sheen=0.20,
                        shadows=((60, 90, 60, 0.34), (18, 26, 18, 0.28))))),
    # 브랜드 색 전면 바탕, 화면의 한 덩어리가 기기 앞으로 커져 나온다
    "premium_popout": dict(
        _COMMON, align="center", cap_area=39.7, max_w=0.78, h_px=84, look=dict(
            tones="solid", backdrop="discs", ground="base",
            caption=dict(top=10.8, tall_top=11.5, gap=12, weight=900, plain_weight=900, line=1.20, tracking=-0.03),
            screen=dict(bezel=12, radius=62, frame="#17181C", edge="#4A4C54", shadows=((0, 30, 44, 0.34),),
                        lift=True, lift_max=1.5, dim=0.06, lift_shadows=((0, 26, 34, 0.40), (0, 6, 9, 0.22))))),
    # 어두운 바탕에 브랜드 색 빛. 기기 두 대가 앞뒤로 겹치고 뒤 기기는 어둠에 잠긴다
    "premium_night": dict(
        _COMMON, arrange="stack", cap_area=39.7, max_w=0.94, h_px=80, sides=["right", "left"],
        stack=dict(dx_pct=17, dy_pct=5, scale_step=0.86), look=dict(
            tones="night", backdrop="night", ground="top",
            caption=dict(top=10.8, tall_top=11.5, gap=14, weight=700, plain_weight=700, line=1.24, tracking=-0.025),
            screen=dict(bezel=12, radius=62, frame="#08090B", edge_tone="rim", dim=0.55,
                        shadows=((0, 0, 70, 0.60), (0, 30, 40, 0.60))))),
})
