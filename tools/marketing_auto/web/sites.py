"""웹 서비스 프로필 읽기. sites/<id>/ 아래에 profile.yaml, capture.yaml, shots/ 가 있다.

스크린샷은 화면마다 두 장이다: <번호>_<이름>.png (휴대폰), pc_<번호>_<이름>.png (PC).
파일 이름순으로 늘어놓으면 휴대폰 n장 다음에 PC n장이 오므로, 프로필의 shot 번호는 휴대폰 것만 적는다.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Mapping

SITES_DIR = Path(__file__).resolve().parent.parent / "sites"
PC_PREFIX = "pc_"
_ID = re.compile(r"[a-z0-9][a-z0-9_]*")


def site_dir(site_id: str) -> Path:
    """사이트 폴더 경로. 폴더 밖을 가리킬 수 있는 이름이면 ValueError."""
    if not _ID.fullmatch(site_id):
        raise ValueError(f"사이트 이름은 영문 소문자, 숫자, _ 만 쓴다: {site_id!r}")
    return SITES_DIR / site_id


def is_site(site_id: str) -> bool:
    return bool(_ID.fullmatch(site_id)) and (SITES_DIR / site_id / "profile.yaml").is_file()


def is_web(app: Mapping) -> bool:
    return app.get("platform") == "web"


def with_paths(profile: Mapping, folder: Path) -> dict:
    """렌더러는 tools/marketing 기준으로 경로를 붙인다. 절대 경로면 그대로 쓰이므로 여기서 바꿔 둔다."""
    brand = dict(profile["brand"])
    if brand.get("logo"):
        brand["logo"] = str(folder / brand["logo"])
    return {**profile, "platform": "web", "brand": brand, "shots_dir": str(folder / "shots")}


def pc_shot(mobile: Path) -> Path:
    return mobile.with_name(PC_PREFIX + mobile.name)
