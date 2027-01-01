"""초안에 쓸 수 있는 사실. 저장소에서 확인되는 것만 돌려준다 (파일 읽기만 한다)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping
from urllib.parse import urlsplit

import yaml

from common.envfile import MARKETING_DIR
from marketing_auto.inputs import facts_numbers, load_facts
from variations import load_app

REPO = MARKETING_DIR.parents[1]
PACKAGES = ("flutter_bloc", "sqflite", "go_router", "flutter_modular", "table_calendar", "rxdart", "get_it", "dio", "retrofit",
            "google_maps_flutter")


@dataclass(frozen=True)
class AppFacts:
    app: Mapping
    features: tuple            # 앱 기능 문장
    dev: tuple                 # 개발 관련 문장
    numbers: frozenset


def dev_facts(app_dir: Path) -> tuple:
    """lib/ 에서 실제로 import 하는 패키지만 사실로 본다 (pubspec 에만 있는 것은 제외)."""
    if not (app_dir / "pubspec.yaml").is_file():
        return ()
    code = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in sorted((app_dir / "lib").rglob("*.dart")))
    shots = (app_dir / "integration_test" / "screenshots_test.dart").is_file()
    return (*(["Flutter로 만들었다"]),
            *(f"코드에서 {p} 패키지를 쓴다" for p in PACKAGES if f"package:{p}/" in code),
            *(["소개 화면은 통합 테스트로 찍었다"] if shots else []))


def load(app_id: str, repo: Path = REPO) -> AppFacts:
    if not app_id.replace("_", "").isalnum():
        raise ValueError(f"잘못된 앱 이름: {app_id}")
    try:
        facts = load_facts(app_id)
    except FileNotFoundError as e:
        raise ValueError(f"{app_id}: apps/{app_id}.yaml 과 ../marketing_auto/facts/{app_id}.yaml 이 필요함") from e
    return AppFacts(load_app(app_id), tuple(f.text for f in facts), dev_facts(repo / "apps" / app_id), facts_numbers(facts))


def resolve_link(app_id: str, given: str) -> tuple:
    """(링크, 경고). 스토어 주소를 추정하지 않는다. apps/<app>.yaml 의 link 또는 --link 만 쓴다."""
    raw = yaml.safe_load((MARKETING_DIR / "apps" / f"{app_id}.yaml").read_text(encoding="utf-8"))
    link = given or raw.get("link") or ""
    if link and (urlsplit(link).scheme != "https" or not urlsplit(link).netloc):
        raise ValueError(f"link 는 https 주소여야 함: {link}")
    return link, () if link else ("확인된 앱 링크가 없어 비워 둠. --link 또는 apps/<app>.yaml 의 link 로 지정하세요",)
