"""홍보물 저장소. state/posts/<id>.json 한 개 = 홍보물 1건, 미디어는 state/media/<sha256>.<확장자> 로 복사한다.

MKT_STATE_DIR 로 위치를 바꿀 수 있다 (CI 는 상태 브랜치 체크아웃을 가리킨다).
상태 변경은 모두 transition()/update() 를 거치고 파일 잠금 안에서 일어난다.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Optional

from common.envfile import MARKETING_DIR
from common.hosting import is_url
from hub.utm import with_utm

STATUSES = ("draft", "pending", "approved", "publishing", "published", "failed", "needs_check",
            "manual_ready", "rejected", "deleted")
TRANSITIONS: Mapping[str, frozenset] = {k: frozenset(v) for k, v in {
    "draft": ("pending",),
    "pending": ("approved", "rejected", "draft"),
    "approved": ("publishing", "manual_ready", "pending", "rejected"),
    "publishing": ("published", "failed", "needs_check"),
    "needs_check": ("published", "failed"),   # 사람이 채널에서 확인한 뒤에만
    "failed": ("pending", "approved", "rejected"),
    "manual_ready": ("published", "rejected"),
    "rejected": ("draft",),
    "published": ("deleted",),
    "deleted": ("draft",),
}.items()}
CONTENT_FIELDS = ("channel", "type", "title", "text", "media", "link", "tags", "options", "ai_generated")
EDITABLE = frozenset({"draft", "pending", "approved", "failed", "rejected"})
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,119}$")
Post = Mapping[str, Any]


class StoreError(RuntimeError):
    pass


def state_dir() -> Path:
    return Path(os.environ.get("MKT_STATE_DIR") or MARKETING_DIR / "state")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_time(s: str) -> datetime:
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise StoreError(f"시간대가 없는 시각: {s} (예: 2027-01-05T10:00:00+09:00)")
    return t.astimezone(timezone.utc)


# ---------------------------------------------------------------- 순수 함수

def content_key(post: Post) -> str:
    """승인과 중복 검사의 기준. 내용이 1바이트라도 다르면 달라진다."""
    raw = json.dumps({k: post.get(k) for k in CONTENT_FIELDS}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def moved(post: Post, status: str, note: str = "", **fields: Any) -> dict:
    if status not in TRANSITIONS.get(post["status"], ()):
        raise StoreError(f"{post['id']}: {post['status']} -> {status} 전이는 허용되지 않음")
    at = now_iso()
    return {**post, **fields, "status": status, "updated_at": at,
            "history": [*post.get("history", []), {"at": at, "status": status, "note": note}]}


def approval_valid(post: Post) -> bool:
    return bool(post.get("approval")) and post["approval"].get("content_key") == content_key(post)


# ---------------------------------------------------------------- 파일

@contextlib.contextmanager
def locked() -> Iterator[None]:
    """프로세스·스레드 간 배타 잠금. 재진입 불가."""
    d = state_dir()
    d.mkdir(parents=True, exist_ok=True)
    with (d / ".lock").open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def _path(post_id: str) -> Path:
    if not ID_RE.match(post_id):
        raise StoreError("잘못된 홍보물 ID")
    return state_dir() / "posts" / f"{post_id}.json"


def _write(post: Post) -> dict:
    p = _path(post["id"])
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(post), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, p)
    return dict(post)


def get(post_id: str) -> dict:
    p = _path(post_id)
    if not p.exists():
        raise StoreError(f"홍보물 없음: {post_id}")
    return json.loads(p.read_text(encoding="utf-8"))


def list_posts(where: Callable[[Post], bool] = lambda p: True) -> list:
    """최신 생성 순."""
    files = (state_dir() / "posts").glob("*.json")
    rows = (json.loads(f.read_text(encoding="utf-8")) for f in files)
    return sorted((r for r in rows if where(r)), key=lambda r: (r["created_at"], r["id"]), reverse=True)


def store_media(m: str) -> str:
    """로컬 파일 -> 'media/<sha>.<ext>' (상태 폴더 기준 상대 경로). URL 과 이미 저장된 경로는 그대로."""
    if is_url(m):
        return m
    if re.fullmatch(r"media/[0-9a-f]{64}\.[a-z0-9]{1,5}", m) and (state_dir() / m).exists():
        return m
    src = Path(m)
    if not src.is_file():
        raise StoreError(f"미디어 파일 없음: {m}")
    with src.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    rel = f"media/{digest}{src.suffix.lower()}"
    dst = state_dir() / rel
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    return rel


def media_paths(post: Post) -> list:
    """게시용: 상대 경로를 절대 경로로."""
    return [m if is_url(m) else str((state_dir() / m).resolve()) for m in post.get("media", [])]


def create(*, app: str, channel: str, type: str, text: str = "", title: str = "", media: list | tuple = (),
           link: str = "", tags: list | tuple = (), options: Mapping[str, Any] | None = None, campaign: str = "default",
           ai_generated: bool = False, scheduled_at: Optional[str] = None, source: str = "manual") -> dict:
    """draft 로 저장한다. link 에는 UTM 이 붙는다 (승인자가 최종 링크를 보게)."""
    at = now_iso()
    slug = re.sub(r"[^a-z0-9_]+", "-", f"{app}-{channel}".lower()).strip("-")
    post = {
        "id": f"{at[:10].replace('-', '')}-{slug}-{secrets.token_hex(3)}", "app": app, "campaign": campaign,
        "channel": channel, "type": type, "title": title, "text": text, "media": [store_media(m) for m in media],
        "link": with_utm(link, channel, app, campaign), "tags": list(tags), "options": dict(options or {}),
        "ai_generated": ai_generated, "status": "draft",
        "scheduled_at": parse_time(scheduled_at).isoformat() if scheduled_at else None,
        "created_at": at, "updated_at": at, "approval": None, "result": None, "error": None, "metrics": None,
        "source": source, "history": [{"at": at, "status": "draft", "note": source}],
    }
    with locked():
        return _write(post)


def transition(post_id: str, status: str, note: str = "", **fields: Any) -> dict:
    with locked():
        return _write(moved(get(post_id), status, note, **fields))


def edit(post_id: str, expected_key: Optional[str] = None, **changes: Any) -> dict:
    """내용 수정. 내용이 바뀌면 승인을 취소하고 draft 로 되돌린다. scheduled_at 만 바꾸면 상태 유지.

    expected_key: 편집자가 본 내용의 content_key. 그 사이 바뀌었으면 거부한다.
    """
    allowed = (set(CONTENT_FIELDS) - {"channel"}) | {"scheduled_at", "campaign"}
    if set(changes) - allowed:
        raise StoreError(f"수정할 수 없는 항목: {', '.join(sorted(set(changes) - allowed))}")
    if "media" in changes:
        changes = {**changes, "media": [store_media(m) for m in changes["media"]]}
    if changes.get("scheduled_at"):
        changes = {**changes, "scheduled_at": parse_time(changes["scheduled_at"]).isoformat()}
    with locked():
        old = get(post_id)
        if old["status"] not in EDITABLE:
            raise StoreError(f"{old['status']} 상태는 수정할 수 없음")
        if expected_key and content_key(old) != expected_key:
            raise StoreError("편집하는 동안 내용이 바뀜. 새로 고친 뒤 다시 수정하세요")
        if changes.get("link"):
            changes = {**changes, "link": with_utm(changes["link"], old["channel"], old["app"], changes.get("campaign", old["campaign"]))}
        at = now_iso()
        new = {**old, **changes, "updated_at": at}
        if content_key(new) != content_key(old):
            new = {**new, "status": "draft", "approval": None, "error": None,
                   "history": [*old["history"], {"at": at, "status": "draft", "note": "내용 수정"}]}
        return _write(new)


def set_metrics(post_id: str, values: Mapping[str, float]) -> dict:
    with locked():
        post = get(post_id)
        point = {"at": now_iso(), **values}
        old = post.get("metrics") or {"series": []}
        return _write({**post, "metrics": {"latest": point, "series": [*old["series"], point][-200:]}})
