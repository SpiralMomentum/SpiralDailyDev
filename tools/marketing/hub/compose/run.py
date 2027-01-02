"""앱 하나 -> 선택한 채널마다 draft 하나. 승인과 게시는 하지 않는다."""
from __future__ import annotations

import sys
from functools import reduce
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence

from common.envfile import MARKETING_DIR
from hub import engine, store
from hub.compose import facts as facts_mod, media, text
from hub.compose.profiles import profile_of
from hub.contract import Channel, validate_post
from hub.registry import all_channels
from hub.utm import with_utm

OUT_DIR = MARKETING_DIR / "out" / "compose"
ProviderFor = Callable[[str], Any]     # 채널 id -> Provider 또는 None


def pick_channels(spec: str, known: Mapping[str, Channel]) -> tuple:
    """'all' 또는 쉼표 목록 -> Channel 들. 없는 이름이면 ValueError."""
    ids = list(known) if spec == "all" else list(dict.fromkeys(s.strip() for s in spec.split(",") if s.strip()))
    unknown = [i for i in ids if i not in known]
    if unknown or not ids:
        raise ValueError(f"알 수 없는 채널: {', '.join(unknown) or '(없음)'} (가능: {', '.join(known)})")
    return tuple(known[i] for i in ids)


def used_texts(app_id: str, ch: Channel) -> tuple:
    """겹치면 안 되는 과거 본문: 다른 채널의 살아 있는 글과 이 채널에 이미 게시한 글."""
    return tuple(p["text"] for p in store.list_posts(
        lambda p: p["app"] == app_id and p["text"] and p["status"] not in ("rejected", "deleted")
        and (p["channel"] != ch.id or p["status"] in ("published", "publishing", "needs_check"))))


def write_copy(ch: Channel, facts: text.AppFacts, turn: int, draft: Mapping, provider: Any, skip: str, used: Sequence[str]) -> tuple:
    """(Generated, 모델을 더 쓰지 않을 이유). draft = 문구를 뺀 나머지. 채널 validate 는 링크가 붙은 상태로 본다."""
    p = profile_of(ch.id)

    def check(c: text.Copy) -> list:
        return validate_post(ch, {**draft, "title": c.title, "text": c.text, "tags": list(c.tags)})
    fallback = text.best_template(p, facts, turn, used, check)
    known = set(check(fallback))       # 미디어 문제처럼 문구를 바꿔도 남는 오류는 재시도 사유가 아니다
    args = dict(fallback=fallback, others=used, check=lambda c: [e for e in check(c) if e not in known])
    try:
        return text.generate(provider, ch.label, p, facts, ch.text_max, skip_reason=skip, turn=turn, **args), skip
    except Exception as e:  # noqa: BLE001 - 모델 오류가 초안 만들기를 막지 않는다
        reason = f"모델 사용 불가: {str(e)[:200]}"
        return text.Generated(fallback, "template", 0, reason), reason


def compose_one(ch: Channel, facts: text.AppFacts, turn: int, *, campaign: str, link: str, schedule: Optional[str], images: Sequence,
                videos: Sequence, provider: Any, skip: str, used: Sequence[str], out: Path, submit: bool, dry_run: bool) -> tuple:
    """(결과 한 줄, 본문, 모델을 더 쓰지 않을 이유)."""
    app_id = facts.app["id"]
    m = media.select(ch, facts.app, turn, out / app_id / ch.id, images, videos)
    own_link = link if profile_of(ch.id).link else ""
    base = {"app": app_id, "channel": ch.id, "type": m.type, "media": list(m.files), "options": {}}
    draft = {**base, "id": "dry-run", "campaign": campaign, "link": with_utm(own_link, ch.id, app_id, campaign), "ai_generated": False}
    g, skip = write_copy(ch, facts, turn, draft, provider, skip, used)
    content = {"title": g.copy.title, "text": g.copy.text, "tags": list(g.copy.tags)}
    problems = validate_post(ch, {**draft, **content})
    source = f"compose:{g.source}" + (f":{provider.name}:{provider.model}" if g.source == "llm" else "")
    notes = [*m.warnings, *(["이 채널은 링크를 넣지 않음 (X 는 비용 13.3배, TikTok 은 홍보 링크 금지)"] if link and not own_link else []),
             *(["다른 채널과 같은 문구. 고쳐 써야 함"] if g.copy.text in used else [])]
    row = {"channel": ch.id, "ok": not problems, "type": m.type, "source": source, "attempts": g.attempts,
           "fallback_reason": g.reason or None, "media_origin": m.origin, "media": list(m.files), **content,
           "link": draft["link"], "warnings": notes, "problems": problems}
    if dry_run:
        return {**row, "id": None, "status": "dry-run"}, g.copy.text, skip
    post = store.create(**base, **content, link=own_link, campaign=campaign, scheduled_at=schedule, source=source)
    row = {**row, "id": post["id"], "status": post["status"]}
    if submit and not problems:
        try:
            row = {**row, "status": engine.submit(post["id"])["status"]}
        except (store.StoreError, KeyError) as e:
            row = {**row, "ok": False, "problems": [str(e)]}
    return row, g.copy.text, skip


def compose_app(app_id: str, channels: Sequence[Channel], *, campaign: str = "default", link: str = "", schedule: Optional[str] = None,
                media_dir: Optional[Path] = None, submit: bool = False, dry_run: bool = False, provider_for: ProviderFor = lambda c: None,
                out: Path = OUT_DIR, log: Callable[[str], None] = lambda s: print(s, file=sys.stderr, flush=True)) -> dict:
    """입력 오류는 ValueError/StoreError. 채널 하나의 실패는 그 줄에만 남는다."""
    facts = facts_mod.load(app_id)
    link, notes = facts_mod.resolve_link(app_id, link)
    if schedule:
        store.parse_time(schedule)
    images, videos = media.user_media(media_dir)
    order = list(all_channels())       # 일부 채널만 골라도 같은 채널은 같은 소재와 문구 순서를 쓴다

    def step(state: tuple, ch: Channel) -> tuple:
        rows, texts, skip = state
        turn = order.index(ch.id) if ch.id in order else len(rows)
        log(f"{ch.id}: 만드는 중")
        try:
            row, body, skip = compose_one(
                ch, facts, turn, campaign=campaign, link=link, schedule=schedule, images=images, videos=videos,
                provider=None if skip else provider_for(ch.id), skip=skip, used=(*texts, *used_texts(app_id, ch)), out=out,
                submit=submit, dry_run=dry_run)
        except Exception as e:  # noqa: BLE001 - 한 채널의 실패가 다른 채널을 막지 않는다
            log(f"{ch.id}: 실패 {type(e).__name__}: {e}")
            return (*rows, {"channel": ch.id, "ok": False, "id": None, "status": "error", "error": f"{type(e).__name__}: {e}"}), texts, skip
        return (*rows, row), (*texts, body), skip

    rows, _, _ = reduce(step, channels, ((), (), ""))
    return {"ok": all(r["ok"] for r in rows), "app": app_id, "campaign": campaign, "dry_run": dry_run, "warnings": list(notes),
            "total": len(rows), "failed": [r["channel"] for r in rows if not r["ok"]],
            "templates": [r["channel"] for r in rows if r.get("source") == "compose:template"], "results": list(rows)}
