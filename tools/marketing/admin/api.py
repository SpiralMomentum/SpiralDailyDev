"""어드민 데이터 조립과 작업. HTTP 는 모른다. 모든 변경은 hub.engine / hub.store 를 거친다."""
from __future__ import annotations

import getpass
import importlib
import json
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Mapping, Optional
from urllib.parse import urlsplit

from admin import credentials
from admin.errors import ApiFail
from common.envfile import ENV_FILE, MARKETING_DIR
from common.hosting import is_url
from hub import engine, registry, store
from hub.contract import Channel, missing_env
from hub.env import channel_env, read_env
from hub.utm import with_utm

Post = Mapping[str, Any]
STUCK_AFTER = timedelta(minutes=30)
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".webm")
EDIT_KEYS = frozenset({"text", "title", "link", "tags", "scheduled_at"})
SECRET_HINTS = ("TOKEN", "SECRET", "PASSWORD", "KEY", "WEBHOOK")


# ---------------------------------------------------------------- 게시 작업 (프로세스 안의 유일한 가변 상태)

class Jobs:
    """게시는 오래 걸리므로 별도 스레드에서 돈다. 스레드는 데몬이 아니어서 종료 전에 끝까지 기다린다.

    daemon=True 는 중간에 끊겨도 되는 로그인 대기용이다.
    """

    def __init__(self, daemon: bool = False) -> None:
        self._daemon = daemon
        self._results: dict = {}
        self._lock = threading.Lock()
        self._threads: dict = {}
        self._errors: dict = {}

    def start(self, key: str, fn: Callable[[], Any], grace: float = 0.4) -> Optional[str]:
        """grace 초 안에 실패하면 그 오류 문구를 돌려준다. 이후의 오류는 errors() 로 보인다."""
        def run() -> None:
            try:
                out = fn()
                with self._lock:
                    self._results[key] = out
            except Exception as e:  # noqa: BLE001 - 스레드 경계
                with self._lock:
                    self._errors[key] = message_of(e)
            finally:
                with self._lock:
                    self._threads.pop(key, None)

        with self._lock:
            if key in self._threads:
                raise ApiFail(409, "이미 게시 중")
            self._errors.pop(key, None)
            self._results.pop(key, None)
            t = self._threads[key] = threading.Thread(target=run, name=f"job-{key}", daemon=self._daemon)
            t.start()
        t.join(grace)
        return self.error(key)

    def error(self, key: str) -> Optional[str]:
        with self._lock:
            return self._errors.get(key)

    def result(self, key: str) -> Any:
        with self._lock:
            return self._results.get(key)

    def clear(self, key: str) -> None:
        with self._lock:
            self._errors.pop(key, None)

    def running(self) -> frozenset:
        with self._lock:
            return frozenset(self._threads)

    def wait(self) -> None:
        with self._lock:
            threads = list(self._threads.values())
        for t in threads:
            t.join()


@dataclass(frozen=True)
class Ctx:
    read_env: Callable[[], Mapping[str, str]] = lambda: read_env(ENV_FILE)
    demo: bool = False
    by: str = field(default_factory=getpass.getuser)
    jobs: Jobs = field(default_factory=Jobs)
    logins: Jobs = field(default_factory=lambda: Jobs(daemon=True))
    env_path: Path = ENV_FILE


def message_of(e: BaseException) -> str:
    if isinstance(e, KeyError):
        return str(e.args[0]) if e.args else "알 수 없는 키"
    return str(e) or type(e).__name__


# ---------------------------------------------------------------- 채널

def channels() -> tuple:
    """(채널 dict, 불러오기 오류). 채널 모듈 하나가 깨져도 화면은 떠야 한다."""
    try:
        return registry.all_channels(), None
    except Exception as e:  # noqa: BLE001
        return {}, f"채널 모듈을 불러오지 못함: {type(e).__name__}: {e}"


def renderer(channel_id: str) -> Optional[Callable[[Post], str]]:
    """채널을 등록한 channels.* 모듈의 render_text."""
    for name, m in sorted(sys.modules.items()):
        if name.startswith("channels.") and callable(getattr(m, "render_text", None)):
            own = [m.CHANNEL] if hasattr(m, "CHANNEL") else list(getattr(m, "CHANNELS", ()))
            if any(c.id == channel_id for c in own):
                return m.render_text
    return None


def plain_text(post: Post) -> str:
    tags = " ".join(f"#{str(t).lstrip('#')}" for t in post.get("tags") or [])
    return "\n\n".join(s for s in (post.get("text", ""), post.get("link", ""), tags) if s)


@lru_cache(maxsize=2000)
def _rendered(raw: str) -> tuple:
    post = json.loads(raw)
    fn = renderer(post["channel"])
    try:
        out = fn({**post, "media": store.media_paths(post)}) if fn else None
    except Exception:  # noqa: BLE001 - 미리보기는 채널 오류와 무관하게 떠야 한다
        out = None
    return (out, True) if isinstance(out, str) else (plain_text(post), False)


@lru_cache(maxsize=2000)
def _problems(raw: str, _files: tuple) -> tuple:
    post = json.loads(raw)
    ch = channels()[0].get(post["channel"])
    if ch is None:
        return (f"채널 모듈 없음: {post['channel']}",)
    try:
        return tuple(str(e) for e in engine.problems(post, ch))
    except Exception as e:  # noqa: BLE001
        return (f"검증 중 오류: {type(e).__name__}",)


def channel_view(ctx: Ctx, ch: Channel, env: Mapping[str, str]) -> dict:
    """값은 넣지 않고 설정 여부만 알린다."""
    cfg = channel_env(ch, env)
    missing = missing_env(ch, cfg)
    return {"id": ch.id, "label": ch.label, "manual": ch.manual, "types": list(ch.types), "text_max": ch.text_max,
            **credentials.channel_extra(ctx, ch, env), "missing": missing, "ready": not missing,
            "setup_url": safe_url(ch.setup_url), "setup_steps": [str(s) for s in ch.setup_steps],
            "can_check": bool(ch.check), "can_token": bool(ch.token_info)}


def secrets_of(env: Mapping[str, str]) -> list:
    """응답에 섞이면 안 되는 값. 긴 값부터 가려 부분 치환을 막는다."""
    declared = {k.name for c in channels()[0].values() for k in c.env if k.secret}
    return sorted({v for k, v in env.items() if len(v) >= 6 and (k in declared or any(h in k for h in SECRET_HINTS))},
                  key=len, reverse=True)


def dump(obj: Any, secrets: list) -> bytes:
    text = json.dumps(obj, ensure_ascii=False, default=str)
    for s in secrets:
        text = text.replace(json.dumps(s, ensure_ascii=False)[1:-1], "***")
    return text.encode()


# ---------------------------------------------------------------- 홍보물 보기

def safe_url(u: Any) -> Optional[str]:
    try:
        p = urlsplit(u or "")
        return u if p.scheme in ("http", "https") and p.hostname else None
    except (ValueError, TypeError, AttributeError):
        return None


@lru_cache(maxsize=4000)
def _image_size(path: str) -> Optional[tuple]:
    from PIL import Image
    try:
        with Image.open(path) as im:
            return im.size
    except Exception:  # noqa: BLE001 - 크기를 몰라도 미리보기는 가능
        return None


def media_view(m: str) -> dict:
    kind = "video" if urlsplit(m).path.lower().endswith(VIDEO_EXT) else "image"
    if is_url(m):
        return {"kind": kind, "url": safe_url(m), "external": True, "missing": False, "size": None}
    path = store.state_dir() / m
    there = path.is_file()
    return {"kind": kind, "url": f"/{m}" if there else None, "external": False, "missing": not there,
            "size": _image_size(str(path)) if there and kind == "image" else None}


ACTIONS_BY_STATUS: Mapping[str, tuple] = {
    "draft": ("submit", "edit"),
    "pending": ("approve", "reject", "edit"),
    "approved": ("publish", "edit", "reject"),
    "failed": ("submit", "edit", "reject"),
    "needs_check": ("confirm_published", "confirm_failed"),
    "manual_ready": ("package", "confirm_published", "reject"),
    "rejected": ("redraft", "edit"),
}


def is_stuck(post: Post, running: frozenset, now: datetime) -> bool:
    return (post["status"] == "publishing" and post["id"] not in running
            and now - store.parse_time(post["updated_at"]) > STUCK_AFTER)


def actions_for(post: Post, ch: Optional[Channel], stuck: bool) -> list:
    if stuck:
        return ["unstick"]
    base = ACTIONS_BY_STATUS.get(post["status"], ())
    manual = bool(ch and ch.manual)
    swapped = ("package" if a == "publish" and manual else a for a in base)
    return [a for a in swapped if ch or a not in ("submit", "approve", "publish", "package")]


def post_view(post: Post, ch: Optional[Channel], jobs: Jobs, now: datetime) -> dict:
    raw = json.dumps({k: post.get(k) for k in ("id", "app", "campaign", *store.CONTENT_FIELDS)}, ensure_ascii=False, sort_keys=True)
    files = tuple((store.state_dir() / m).is_file() for m in post.get("media", []) if not is_url(m))
    rendered, exact = _rendered(raw)
    running = jobs.running()
    stuck = is_stuck(post, running, now)
    result = post.get("result") or {}
    sched = post.get("scheduled_at")
    return {
        **{k: post.get(k) for k in ("id", "app", "campaign", "channel", "type", "title", "text", "tags", "ai_generated",
                                    "status", "scheduled_at", "created_at", "updated_at", "error", "metrics", "history", "source")},
        "options": {k: v for k, v in (post.get("options") or {}).items() if isinstance(v, (str, int, float, bool))},
        "link": safe_url(post.get("link")), "link_raw": post.get("link") or "",
        "media": [media_view(m) for m in post.get("media", [])],
        "rendered": rendered, "rendered_exact": exact, "content_key": store.content_key(post),
        "approval": post.get("approval") and {k: post["approval"].get(k) for k in ("by", "at")},
        "result": {"permalink": safe_url(result.get("permalink")), "media_id": result.get("media_id"),
                   "published_at": result.get("published_at")} if result else None,
        "problems": list(_problems(raw, files)) if post["status"] in store.EDITABLE else [],
        "manual": bool(ch and ch.manual), "stuck": stuck, "job_error": jobs.error(post["id"]),
        "overdue": bool(sched) and post["status"] in store.EDITABLE and store.parse_time(sched) <= now,
        "actions": actions_for(post, ch, stuck),
    }


@lru_cache(maxsize=1)
def apps() -> dict:
    """apps/*.yaml -> {id: {name, color}}. 미리보기의 계정 이름과 색."""
    import yaml

    def one(p: Path) -> Optional[tuple]:
        try:
            d = yaml.safe_load(p.read_text(encoding="utf-8"))
            return str(d["id"]), {"name": str(d["name"]), "color": str((d.get("brand") or {}).get("primary") or "")}
        except (OSError, yaml.YAMLError, KeyError, TypeError, AttributeError):
            return None
    rows = (one(p) for p in sorted((MARKETING_DIR / "apps").glob("*.yaml")) if not p.name.startswith("_"))
    return dict(r for r in rows if r)


def state(ctx: Ctx, now: Optional[datetime] = None) -> dict:
    chs, err = channels()
    env = ctx.read_env()
    t = now or datetime.now(timezone.utc)
    return {"demo": ctx.demo, "error": err, "apps": apps(), "statuses": list(store.STATUSES),
            "channels": [channel_view(ctx, c, env) for c in chs.values()],
            "shared": credentials.shared_view(env), "env_file": credentials.file_view(ctx),
            "posts": [post_view(p, chs.get(p["channel"]), ctx.jobs, t) for p in store.list_posts()]}


def registered_media() -> frozenset:
    return frozenset(m for p in store.list_posts() for m in p.get("media", []) if not is_url(m))


# ---------------------------------------------------------------- 작업

def _str(body: Mapping, key: str, limit: int = 500) -> str:
    v = body.get(key, "")
    if not isinstance(v, str) or len(v) > limit:
        raise ApiFail(400, f"{key} 값이 올바르지 않음")
    return v.strip()


def _http_or_empty(body: Mapping, key: str) -> Optional[str]:
    v = _str(body, key, 2000)
    if v and not safe_url(v):
        raise ApiFail(400, "링크는 http:// 또는 https:// 주소만 가능")
    return v or None


def _seen(post: Post, body: Mapping) -> Post:
    """화면에 보인 내용과 지금 저장된 내용이 같아야 한다."""
    if body.get("content_key") != store.content_key(post):
        raise ApiFail(409, "화면에 보인 뒤 내용이 바뀜. 새 내용을 확인하고 다시 시도하세요")
    return post


def edit_changes(post: Post, raw: Any) -> dict:
    """편집 요청 -> store.edit 인자 (순수 함수)."""
    if not isinstance(raw, dict) or not raw or set(raw) - EDIT_KEYS:
        raise ApiFail(400, "수정할 항목이 올바르지 않음")
    strings = {k: _str(raw, k, 100_000) for k in ("text", "title") if k in raw}
    tags = raw.get("tags", [])
    if not isinstance(tags, list) or len(tags) > 100 or not all(isinstance(t, str) and len(t) <= 200 for t in tags):
        raise ApiFail(400, "tags 값이 올바르지 않음")
    when = raw.get("scheduled_at")
    if when is not None:
        try:
            store.parse_time(_str(raw, "scheduled_at", 64))
        except ValueError:
            raise ApiFail(400, "예약 시각 형식이 올바르지 않음") from None
    link = {"link": with_utm(_http_or_empty(raw, "link") or "", post["channel"], post["app"], post["campaign"])} if "link" in raw else {}
    return {**strings, **link,
            **({"tags": [t.strip().lstrip("#") for t in tags if t.strip().lstrip("#")]} if "tags" in raw else {}),
            **({"scheduled_at": when} if "scheduled_at" in raw else {})}


def do_publish(ctx: Ctx, post: Post, body: Mapping) -> dict:
    ch = registry.get_channel(post["channel"])
    if ch.manual:
        raise ApiFail(400, "수동 채널은 패키지를 만들어 직접 올린다")
    env = ctx.read_env()
    err = ctx.jobs.start(post["id"], lambda: engine.publish(post["id"], env))
    if err:
        raise ApiFail(409, err)
    return {"started": True}


def do_package(ctx: Ctx, post: Post, body: Mapping) -> dict:
    try:
        build = importlib.import_module("hub.package").build_package
    except (ImportError, AttributeError):
        raise ApiFail(503, "패키지 기능(hub/package.py)이 아직 없음") from None
    if not registry.get_channel(post["channel"]).manual:
        raise ApiFail(400, "수동 채널에서만 패키지를 만든다")
    ready = engine.publish(post["id"], ctx.read_env()) if post["status"] == "approved" else post
    return {"package": str(build(ready))}


def resolve(to: str) -> Callable[[Ctx, Post, Mapping], Any]:
    def run(ctx: Ctx, post: Post, body: Mapping) -> dict:
        if post["status"] not in ("needs_check", "manual_ready"):
            raise ApiFail(409, "확정할 수 있는 상태가 아님")
        fields = {"error": None, "result": {"media_id": _str(body, "media_id"), "permalink": _http_or_empty(body, "url"),
                                            "published_at": store.now_iso()}} if to == "published" else {}
        return store.transition(post["id"], to, f"사람이 확인: {ctx.by}", **fields)
    return run


def unstick(ctx: Ctx, post: Post, body: Mapping) -> dict:
    if not is_stuck(post, ctx.jobs.running(), datetime.now(timezone.utc)):
        raise ApiFail(409, "아직 게시가 진행 중일 수 있음")
    return store.transition(post["id"], "needs_check", "게시 프로세스가 중단된 것으로 보임. 채널에서 직접 확인 필요")


POST_ACTIONS: Mapping[str, Callable[[Ctx, Post, Mapping], Any]] = {
    "submit": lambda c, p, b: engine.submit(p["id"]),
    "approve": lambda c, p, b: engine.approve(p["id"], c.by, _str(b, "content_key")),
    "reject": lambda c, p, b: engine.reject(p["id"], c.by, _str(b, "reason")),
    "redraft": lambda c, p, b: store.transition(p["id"], "draft", "초안으로 되돌림"),
    "edit": lambda c, p, b: store.edit(p["id"], expected_key=b.get("content_key") or None, **edit_changes(p, b.get("changes"))),
    "publish": do_publish,
    "package": do_package,
    "confirm_published": resolve("published"),
    "confirm_failed": resolve("failed"),
    "unstick": unstick,
}
BULK = ("submit", "approve")


def act(ctx: Ctx, action: str, post_id: str, body: Mapping) -> dict:
    fn = POST_ACTIONS.get(action)
    if not fn:
        raise ApiFail(404, "없는 작업")
    try:
        out = fn(ctx, _seen(store.get(post_id), body), body)
    except store.StoreError as e:
        raise ApiFail(409, str(e)) from None
    except KeyError as e:
        raise ApiFail(409, message_of(e)) from None
    if action != "publish":
        ctx.jobs.clear(post_id)
    return {"ok": True, **{k: out[k] for k in ("status", "package", "started") if k in out}}


def bulk(ctx: Ctx, body: Mapping) -> dict:
    """건별로 처리하고 건별 결과를 준다. 하나가 막혀도 나머지는 진행한다."""
    action, items = body.get("action"), body.get("items")
    if action not in BULK or not isinstance(items, list) or not 0 < len(items) <= 200 or not all(isinstance(i, dict) for i in items):
        raise ApiFail(400, "일괄 작업 요청이 올바르지 않음")

    def one(i: Mapping) -> dict:
        try:
            return {"id": i.get("id"), **act(ctx, action, _str(i, "id"), i)}
        except ApiFail as e:
            return {"id": i.get("id"), "ok": False, "error": str(e)}
    return {"results": [one(i) for i in items]}


# ---------------------------------------------------------------- 채널 조회 (외부 호출. 버튼을 누를 때만)

def _check(ch: Channel, env: Mapping) -> dict:
    return {"account": {str(k): v for k, v in dict(ch.check(env) or {}).items() if isinstance(v, (str, int, float, bool))}}


def _token(ch: Channel, env: Mapping) -> dict:
    t = ch.token_info(env)
    days = (store.parse_time(t.expires_at) - datetime.now(timezone.utc)).days if t.expires_at else None
    return {"expires_at": t.expires_at, "days": days, "note": t.note, "refreshable": t.refreshable}


CHANNEL_ACTIONS: Mapping[str, tuple] = {"check": ("check", _check), "token": ("token_info", _token)}


def channel_act(ctx: Ctx, action: str, channel_id: str) -> dict:
    attr, fn = CHANNEL_ACTIONS.get(action) or (None, None)
    ch = channels()[0].get(channel_id)
    if not fn or not ch:
        raise ApiFail(404, "없는 채널 또는 작업")
    if not getattr(ch, attr):
        raise ApiFail(400, f"{ch.label}: 이 채널은 지원하지 않음")
    env = channel_env(ch, ctx.read_env())
    missing = missing_env(ch, env)
    if missing:
        raise ApiFail(409, f"설정 누락: {', '.join(missing)}")
    try:
        return {"ok": True, **fn(ch, env)}
    except Exception as e:  # noqa: BLE001 - 채널 쪽 오류를 화면에 그대로 알린다 (비밀값은 dump 에서 가린다)
        raise ApiFail(502, message_of(e)) from None
