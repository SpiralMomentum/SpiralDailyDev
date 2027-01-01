"""승인된 홍보물만 게시하는 유일한 경로. CLI, 예약 실행, 어드민이 모두 이 함수를 쓴다."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from common.hosting import is_url
from common.http_api import ApiError
from hub import store
from hub.contract import AmbiguousPublish, Channel, ChannelError, missing_env, validate_post
from hub.env import channel_env, read_env
from hub.registry import get_channel

Post = Mapping[str, Any]


def problems(post: Post, ch: Channel) -> list:
    """내용 문제 (토큰 누락은 제외)."""
    runtime = {**post, "media": store.media_paths(post)}
    gone = [f"미디어 파일 없음: {Path(m).name}" for m in runtime["media"] if not is_url(m) and not Path(m).is_file()]
    return gone or validate_post(ch, runtime)


def submit(post_id: str) -> dict:
    """검증 후 승인 대기로."""
    post = store.get(post_id)
    errs = problems(post, get_channel(post["channel"]))
    if errs:
        raise store.StoreError("; ".join(errs))
    return store.transition(post_id, "pending", "승인 요청")


def approve(post_id: str, by: str, expected_key: str) -> dict:
    """expected_key: 승인자가 본 내용의 content_key. 그 사이 내용이 바뀌었으면 거부한다."""
    with store.locked():
        post = store.get(post_id)
        if store.content_key(post) != expected_key:
            raise store.StoreError("미리보기 이후 내용이 바뀜. 다시 확인 후 승인하세요")
        return store._write(store.moved(post, "approved", f"승인: {by}",
                                        approval={"by": by, "at": store.now_iso(), "content_key": expected_key}))


def reject(post_id: str, by: str, reason: str = "") -> dict:
    return store.transition(post_id, "rejected", f"반려: {by} {reason}".strip(), approval=None)


def duplicate_of(post: Post) -> Optional[str]:
    key = store.content_key(post)
    return next((p["id"] for p in store.list_posts(lambda p: p["status"] in ("published", "publishing", "needs_check"))
                 if p["id"] != post["id"] and p["app"] == post["app"] and store.content_key(p) == key), None)


def _claim(post_id: str, ch: Channel, env: Mapping[str, str]) -> dict:
    """잠금 안에서 모든 조건을 확인하고 publishing 으로 바꾼다."""
    with store.locked():
        post = store.get(post_id)
        if post["status"] != "approved" or not store.approval_valid(post):
            raise store.StoreError(f"{post_id}: 승인되지 않은 홍보물 (상태 {post['status']})")
        errs = problems(post, ch)
        if errs:
            raise store.StoreError("; ".join(errs))
        missing = missing_env(ch, env)
        if missing and not ch.manual:
            raise store.StoreError(f"{ch.label} 설정 누락: {', '.join(missing)}")
        dup = duplicate_of(post)
        if dup:
            raise store.StoreError(f"같은 내용이 이미 게시됨: {dup}")
        return store._write(store.moved(post, "manual_ready" if ch.manual else "publishing", error=None))


def error_dict(e: Exception) -> dict:
    return {"at": store.now_iso(), "message": str(e) if isinstance(e, (ChannelError, ApiError, store.StoreError))
            else f"{type(e).__name__}: {e}", "code": getattr(e, "code", None), "transient": bool(getattr(e, "transient", False))}


def publish(post_id: str, env: Mapping[str, str] | None = None) -> dict:
    """게시하고 최종 상태의 홍보물을 돌려준다. 채널 오류는 예외가 아니라 failed/needs_check 상태로 남는다.

    승인·검증·설정 문제는 StoreError 로 올리고 상태를 바꾸지 않는다.
    """
    ch = get_channel(store.get(post_id)["channel"])
    cfg = channel_env(ch, read_env() if env is None else env)
    post = _claim(post_id, ch, cfg)
    if ch.manual:
        return post
    try:
        r = ch.publish(cfg, {**post, "media": store.media_paths(post)})
    except AmbiguousPublish as e:
        return store.transition(post_id, "needs_check", "게시 여부 불명. 채널에서 직접 확인 필요", error=error_dict(e))
    except (ChannelError, ApiError) as e:
        # 기존 http_api 의 네트워크/5xx 오류는 게시 여부를 단정할 수 없다
        unsure = isinstance(e, ApiError) and e.status >= 500
        return store.transition(post_id, "needs_check" if unsure else "failed", "게시 실패", error=error_dict(e))
    except Exception as e:  # noqa: BLE001 - 어디까지 진행됐는지 모르므로 자동 재시도 대상에서 뺀다
        return store.transition(post_id, "needs_check", "예상 밖 오류", error=error_dict(e))
    return store.transition(post_id, "published", "게시 완료", result={
        "media_id": r.media_id, "permalink": r.permalink, "published_at": store.now_iso(), **dict(r.extra)})


def due(now: Optional[datetime] = None) -> list:
    """예약 시각이 지난 승인 건 (오래된 예약 순). 예약이 없는 승인 건은 자동 게시하지 않는다."""
    t = now or datetime.now(timezone.utc)
    rows = store.list_posts(lambda p: p["status"] == "approved" and p.get("scheduled_at")
                            and store.parse_time(p["scheduled_at"]) <= t)
    return sorted(rows, key=lambda p: p["scheduled_at"])


def delete(post_id: str, env: Mapping[str, str] | None = None) -> dict:
    """게시물을 채널에서 지우고 deleted 로 기록한다. 실패하면 published 로 남는다."""
    post = store.get(post_id)
    ch = get_channel(post["channel"])
    media_id = (post.get("result") or {}).get("media_id")
    if post["status"] != "published":
        raise store.StoreError(f"게시된 홍보물만 삭제할 수 있음 (상태 {post['status']})")
    if ch.delete is None or not media_id:
        raise store.StoreError(f"{ch.label}: API 삭제를 지원하지 않음. 앱에서 직접 삭제하세요")
    cfg = channel_env(ch, read_env() if env is None else env)
    missing = missing_env(ch, cfg)
    if missing:
        raise store.StoreError(f"{ch.label} 설정 누락: {', '.join(missing)}")
    ch.delete(cfg, media_id)
    return store.transition(post_id, "deleted", "채널에서 삭제")
