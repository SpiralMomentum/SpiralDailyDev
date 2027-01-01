"""이 패키지가 쓰는 스타일: 기존 스타일(tools/marketing, 읽기 전용) 위에 바꿀 것만 덮는다.

3D 스타일은 기존에 표지(와 마지막 장)만 입체였다. 여기서는 네 장 모두 입체이고,
장마다 방향을 번갈아 넘길 때 리듬이 생기게 한다. 표지의 각도가 가장 크고, 안쪽 장은 화면 글자를 읽기 쉽게 조금 눕힌다.
"""
from __future__ import annotations

from types import MappingProxyType
from typing import Mapping

from marketing_auto.bridge import STYLES


def _pose(yaw: float, pitch: float, roll: float) -> dict:
    return dict(yaw=yaw, pitch=pitch, roll=roll)


_ALL_3D: Mapping[str, dict] = {
    "cover_3d": dict(
        poses_by_slide=[[_pose(-24, 8, 5)], [_pose(19, 6, -4)], [_pose(-19, 6, 4)], [_pose(22, 7, -5)]],
        shifts=[6, -4, 4, -5]),
    "cover_3d_dark": dict(
        poses_by_slide=[[_pose(26, 8, -6)], [_pose(-19, 6, 4)], [_pose(19, 6, -4)], [_pose(-20, 6, 4)]],
        shifts=[-6, 4, -4, 6]),
    # 겹침: [뒤 카드, 앞 카드]. 뒤 카드가 나오는 쪽과 도는 방향을 함께 뒤집는다
    "cover_3d_stack": dict(
        poses_by_slide=[[_pose(-30, 6, 6), _pose(-20, 8, 3)], [_pose(26, 5, -5), _pose(17, 6, -3)],
                        [_pose(-26, 5, 5), _pose(-17, 6, 3)], [_pose(28, 6, -6), _pose(19, 7, -3)]],
        sides=["left", "right", "left", "right"]),
}

AUTO_STYLES: Mapping[str, Mapping] = MappingProxyType(
    {name: {**style, **_ALL_3D.get(name, {})} for name, style in STYLES.items()})
