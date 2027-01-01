"""게시물 반응 수집."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Optional

from hub import slack, store
from hub.contract import missing_env
from hub.env import channel_env
from hub.registry import all_channels

WINDOW = timedelta(days=30)
DENIED = (401, 403)


def recent(post: Mapping[str, Any], now: datetime) -> bool:
    at = (post.get("result") or {}).get("published_at")
    return post["status"] == "published" and bool(at) and now - store.parse_time(at) <= WINDOW


def skip_reason(post: Mapping[str, Any], env: Mapping[str, str]) -> Optional[str]:
    ch = all_channels().get(post["channel"])
    if ch is None:
        return "알 수 없는 채널"
    missing = missing_env(ch, channel_env(ch, env))
    return (not ch.metrics and "지원하지 않는 채널") or (missing and f"설정 누락: {', '.join(missing)}") or (
        not post["result"].get("media_id") and "media_id 없음") or None


def collect(env: Mapping[str, str], now: Optional[datetime] = None) -> dict:
    t = now or datetime.now(timezone.utc)
    updated, skipped, denied = [], [], {}
    for post in store.list_posts(lambda p: recent(p, t)):
        pid, cid = post["id"], post["channel"]
        why = denied.get(cid) or skip_reason(post, env)
        if not why:
            ch = all_channels()[cid]
            try:
                values = dict(ch.metrics(channel_env(ch, env), post["result"]["media_id"]))
                why = None if values else "값 없음"
                if values:
                    store.set_metrics(pid, values)
                    updated.append({"id": pid, **values})
            except Exception as e:  # noqa: BLE001 - 한 건의 오류가 나머지를 막지 않게 한다
                why = slack.mask(f"{type(e).__name__}: {e}", env)
                if getattr(e, "status", 0) in DENIED:
                    why = denied[cid] = f"권한 없음: {why}"
        if why:
            print(f"[metrics] {pid} 건너뜀: {why}", file=sys.stderr, flush=True)
            skipped.append({"id": pid, "channel": cid, "reason": why})
    return {"updated": updated, "skipped": skipped}
