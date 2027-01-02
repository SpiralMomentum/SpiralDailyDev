"""초안 일괄 생성과 수동 채널 패키지."""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any, Callable

from hub import store
from hub.commands import Command

LLMS = ("ollama", "command", "fixture", "none")


def fixture_provider(path: Path) -> Callable[[str], Any]:
    """YAML {채널 id: {title, text, tags} 또는 그 목록(재시도 순서)}. 없는 채널은 None (템플릿)."""
    import yaml
    from marketing_auto.llm import FixtureProvider
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("fixture 는 {채널 id: {title, text, tags}} 형식이어야 함")
    return lambda cid: FixtureProvider([json.dumps(x, ensure_ascii=False) for x in
                                        (data[cid] if isinstance(data[cid], list) else [data[cid]])]) if cid in data else None


def provider_factory(llm: str | None, model: str | None, fixture: str | None) -> Callable[[str], Any]:
    """기본값은 marketing_auto 설정(MKT_AUTO_*)."""
    import hub.compose  # noqa: F401  (marketing_auto 경로 준비)
    from marketing_auto.bridge import WORK_DIR
    from marketing_auto.config import load_config
    from marketing_auto.llm import make_provider
    cfg = load_config()
    cfg = dataclasses.replace(cfg, llm=llm or cfg.llm, model=model or cfg.model)
    if cfg.llm == "none":
        return lambda cid: None
    if cfg.llm == "fixture":
        if not fixture:
            raise ValueError("--llm fixture 는 --fixture 파일이 필요함")
        return fixture_provider(Path(fixture))
    provider = make_provider(cfg, WORK_DIR / "llm_cache")
    return lambda cid: provider


def compose(a):
    from hub.compose import run
    from hub.registry import all_channels
    result = run.compose_app(
        a.app, run.pick_channels(a.channels, all_channels()), campaign=a.campaign, link=a.link, schedule=a.schedule,
        media_dir=Path(a.media_dir) if a.media_dir else None, submit=a.submit, dry_run=a.dry_run,
        provider_for=provider_factory(a.llm, a.model, a.fixture))
    return result, 0 if result["ok"] else 1


def package(a):
    from hub.package import build_package
    folder = build_package(store.get(a.id), Path(a.out) if a.out else None)
    return {"id": a.id, "folder": str(folder), "files": sorted(p.name for p in folder.iterdir())}, 0


COMMANDS = (
    Command("compose", "앱 하나의 채널별 초안을 한 번에 만들기 (승인은 하지 않음)", compose, (
        (("--app",), {"required": True}),
        (("--campaign",), {"default": "default"}),
        (("--channels",), {"default": "all", "help": "쉼표 목록 또는 all"}),
        (("--media-dir",), {"help": "이 폴더의 이미지·영상을 이름순으로 쓴다"}),
        (("--schedule",), {"help": "예약 시각. 예: 2027-01-05T10:00:00+09:00"}),
        (("--link",), {"default": "", "help": "앱 링크 (https). 없으면 apps/<app>.yaml 의 link"}),
        (("--submit",), {"action": "store_true", "help": "검증을 통과한 초안을 승인 대기로"}),
        (("--dry-run",), {"action": "store_true", "help": "저장하지 않고 결과만 (소재 파일은 out/compose 에 생긴다)"}),
        (("--llm",), {"choices": LLMS, "help": "기본값 MKT_AUTO_LLM. none 은 사실 템플릿만"}),
        (("--model",), {"help": "기본값 MKT_AUTO_MODEL"}),
        (("--fixture",), {"help": "--llm fixture 응답 YAML {채널: {title, text, tags}}"}))),
    Command("package", "수동 채널용 폴더 만들기", package, ((("id",), {}), (("--out",), {"help": "기본 state/packages"}))),
)
