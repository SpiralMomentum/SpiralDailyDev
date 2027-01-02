"""Slack 승인 요청·수집과 알림. 공개 서버 없이 폴링만 쓴다.

승인 = 요청 메시지에 SLACK_APPROVER_IDS 사용자가 단 :white_check_mark:, 반려 = :x: (둘 다 있으면 반려).
상태는 state/slack.json (requests: 홍보물별 요청, alerts: 보낸 알림 키). 토큰은 저장하지 않는다.
필요 권한: chat:write, files:write, reactions:read. 봇을 채널에 초대해야 한다.

확인한 문서 (2027-01-01)
- https://docs.slack.dev/reference/methods/files.upload (2025-11-12 종료 예정으로 공지됨, 쓰지 않는다)
- https://docs.slack.dev/reference/methods/files.getUploadURLExternal , files.completeUploadExternal
- https://docs.slack.dev/reference/methods/chat.postMessage , reactions.get
- https://docs.slack.dev/messaging/formatting-message-text , https://docs.slack.dev/apis/web-api/rate-limits
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from common.hosting import is_url
from hub import engine, rest, store
from hub.contract import ChannelError
from hub.registry import renderer

API = "https://slack.com/api/"
APPROVE, REJECT = "white_check_mark", "x"
PREVIEW_MAX = 2800      # 이스케이프 후 길이. 4,000자를 넘으면 Slack 이 메시지를 나눈다
ALERTS_KEPT = 500
SECRET_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|KEY|WEBHOOK|PAT$")
FAILURES = (ChannelError, store.StoreError, OSError, ValueError, KeyError, TypeError)
Env = Mapping[str, str]
Post = Mapping[str, Any]


def log(msg: str) -> None:
    print(f"[slack] {msg}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------- 순수 함수

def configured(env: Env) -> bool:
    return bool(env.get("SLACK_BOT_TOKEN") and env.get("SLACK_CHANNEL_ID"))


def approvers(env: Env) -> frozenset:
    return frozenset(x for x in re.split(r"[,\s]+", env.get("SLACK_APPROVER_IDS", "")) if x)


def escape(text: str) -> str:
    """<!channel>, <@U..> 가 멘션으로 해석되지 않게 한다."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def mask(text: str, env: Env) -> str:
    for v in sorted((v for k, v in env.items() if SECRET_NAME.search(k) and len(v) >= 6), key=len, reverse=True):
        text = text.replace(v, "***")
    return text


def clip(text: str, limit: int = PREVIEW_MAX) -> tuple:
    """(이스케이프한 글, 잘렸는지)"""
    cut = text
    while len(escape(cut)) > limit:
        cut = cut[:-max(1, (len(escape(cut)) - limit) // 5)]
    return escape(cut), cut != text


def round_of(post: Post) -> str:
    """마지막 승인 요청 시각. 같은 내용을 다시 요청하면 예전 반응을 쓰지 않는다."""
    return next((h["at"] for h in reversed(post.get("history", [])) if h["status"] == "pending"), "")


def is_current(entry: Optional[Mapping[str, Any]], post: Post) -> bool:
    """요청 메시지가 지금 내용·예약 시각·요청 회차와 같은지."""
    return bool(entry) and not entry.get("decided") and post["status"] == "pending" and (
        entry["content_key"], entry["scheduled_at"], entry["round"]
    ) == (store.content_key(post), post.get("scheduled_at"), round_of(post))


def decide(reactions: list, allowed: frozenset) -> Optional[tuple]:
    """(결정, 사용자) 또는 None. 허용 목록 밖의 반응은 무시한다."""
    by = {r["name"]: sorted(allowed & set(r.get("users", []))) for r in reactions}
    return next(((name, by[name][0]) for name in (REJECT, APPROVE) if by.get(name)), None)


def request_text(post: Post, body: str) -> tuple:
    """(메시지, 본문이 잘렸는지)"""
    shown, cut = clip(body)
    options = json.dumps(post.get("options") or {}, ensure_ascii=False, sort_keys=True)
    rows = (
        "승인 요청 (WAITING_FOR_USER)",
        f"ID: {post['id']}",
        f"앱 / 채널 / 형식: {escape(post['app'])} / {post['channel']} / {post['type']}",
        f"예약: {post.get('scheduled_at') or '없음 (승인 후 직접 게시)'}",
        post.get("title") and f"제목: {escape(post['title'][:300])}",
        post.get("link") and f"링크: {escape(post['link'])}",
        options != "{}" and f"옵션: {escape(options[:500])}",
        post.get("ai_generated") and "AI 생성 표시: 예",
        *(f"미디어: {escape(m)}" for m in post.get("media", []) if is_url(m)),
        any(not is_url(m) for m in post.get("media", [])) and "미디어 파일: 스레드 확인",
        "", shown, cut and "(일부만 표시. 전문은 스레드의 파일 확인)", "",
        f"승인은 :{APPROVE}: / 반려는 :{REJECT}: 반응을 달아 주세요.",
    )
    return "\n".join(r for r in rows if isinstance(r, str)), cut


# ---------------------------------------------------------------- 상태 파일

def load_state() -> dict:
    p = store.state_dir() / "slack.json"
    raw = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    return {"requests": raw.get("requests", {}), "alerts": raw.get("alerts", {})}


def update_state(change: Callable[[dict], dict]) -> dict:
    d = store.state_dir()
    d.mkdir(parents=True, exist_ok=True)
    with (d / ".slack.lock").open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        new = change(load_state())
        tmp = d / "slack.json.tmp"
        tmp.write_text(json.dumps(new, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, d / "slack.json")
        return new


def put_request(post_id: str, entry: Optional[Mapping[str, Any]]) -> None:
    """entry 가 None 이면 지운다."""
    update_state(lambda s: {**s, "requests": {**{k: v for k, v in s["requests"].items() if k != post_id},
                                              **({post_id: dict(entry)} if entry else {})}})


# ---------------------------------------------------------------- API

def api(env: Env, method: str, *, http: str = "POST", retries: int = 0, **params: Any) -> dict:
    token = env["SLACK_BOT_TOKEN"]
    sent = {"query": params} if http == "GET" else {"form": params}
    r = rest.request(http, API + method, label=f"Slack {method}", headers={"Authorization": f"Bearer {token}"},
                     retries=retries, secrets=[token], timeout=30, **sent).json()
    if not r.get("ok"):
        raise ChannelError(f"Slack {method}: {r.get('error')}", code=r.get("error"))
    return r


def post_message(env: Env, text: str, **params: Any) -> dict:
    """text 는 호출자가 이스케이프한다. link_names 를 보내지 않으므로 '@channel' 글자는 멘션이 아니다."""
    return api(env, "chat.postMessage", **{"channel": env["SLACK_CHANNEL_ID"], "text": text, "mrkdwn": "false",
                                           "unfurl_links": "false", "unfurl_media": "false", **params})


def upload(env: Env, name: str, data: bytes) -> str:
    """파일을 올리고 file_id 를 돌려준다. completeUploadExternal 전에는 아무에게도 보이지 않는다."""
    r = api(env, "files.getUploadURLExternal", filename=name, length=len(data))
    rest.request("POST", r["upload_url"], label="Slack 파일 전송", data=data, timeout=300, ok=(200,),
                 headers={"Content-Type": "application/octet-stream"}, secrets=[r["upload_url"]])
    return r["file_id"]


def attach(env: Env, entry: Mapping[str, Any], files: list) -> None:
    ids = [{"id": upload(env, name, data), "title": name} for name, data in files]
    if ids:
        api(env, "files.completeUploadExternal", files=json.dumps(ids), channel_id=entry["channel"], thread_ts=entry["ts"])


# ---------------------------------------------------------------- 승인

def final_text(post: Post) -> str:
    """채널이 실제로 게시할 본문 (render_text). 없으면 저장된 본문."""
    try:
        return renderer(post["channel"])({**post, "media": store.media_paths(post)})
    except Exception:  # noqa: BLE001 - 미리보기 실패가 승인 요청을 막지 않게 한다
        return "\n".join(x for x in (post.get("text", ""), " ".join(f"#{t}" for t in post.get("tags", []))) if x)


def preview_files(post: Post, body: str, cut: bool) -> list:
    local = [Path(m) for m in store.media_paths(post) if not is_url(m)]
    return [*([("full_text.txt", body.encode())] if cut else []),
            *((f"{i}{p.suffix}", p.read_bytes()) for i, p in enumerate(local, 1))]


def request_one(env: Env, post: Post) -> bool:
    """승인 요청 메시지 한 건. 파일 첨부만 실패했으면 다음 실행 때 같은 스레드에 다시 붙인다."""
    body = final_text(post)
    text, cut = request_text(post, body)
    entry = load_state()["requests"].get(post["id"])
    if is_current(entry, post) and entry["files_ok"]:
        return False
    if not is_current(entry, post):
        r = post_message(env, text)
        entry = {"channel": r["channel"], "ts": r["ts"], "content_key": store.content_key(post),
                 "scheduled_at": post.get("scheduled_at"), "round": round_of(post), "files_ok": False, "decided": None}
        put_request(post["id"], entry)
    attach(env, entry, preview_files(post, body, cut))
    put_request(post["id"], {**entry, "files_ok": True})
    return True


def request_approvals(env: Env, limit: int = 20, sleep: Callable[[float], None] = time.sleep) -> list:
    """승인 대기 건의 미리보기를 보낸다. 승인자 목록이 비어 있으면 아무것도 보내지 않는다."""
    if not configured(env) or not approvers(env):
        return []
    sent = []
    for post in reversed(store.list_posts(lambda p: p["status"] == "pending")):
        if len(sent) >= limit:
            break
        try:
            if request_one(env, post):
                sent.append(post["id"])
                sleep(1)  # 채널당 초당 1건
        except FAILURES as e:
            log(f"{post['id']} 승인 요청 실패: {mask(str(e), env)}")
    return sent


def apply_decision(env: Env, post_id: str, entry: Mapping[str, Any], decision: str, user: str) -> dict:
    by = f"slack:{user}"
    try:
        {APPROVE: lambda: engine.approve(post_id, by, entry["content_key"]),
         REJECT: lambda: engine.reject(post_id, by)}[decision]()
        out, note = {"id": post_id, "decision": decision}, {APPROVE: "승인 반영됨", REJECT: "반려 반영됨"}[decision]
    except store.StoreError as e:
        out, note = {"id": post_id, "decision": decision, "error": str(e)}, f"반영하지 못함: {e}"
    put_request(post_id, {**entry, "decided": decision})
    try:
        post_message(env, escape(note), thread_ts=entry["ts"])
    except FAILURES as e:
        log(f"{post_id} 결과 답글 실패: {mask(str(e), env)}")
    return out


def collect_approvals(env: Env) -> list:
    """반응을 읽어 승인·반려한다. 통신이 안 되면 승인 대기 상태를 그대로 둔다."""
    allowed = approvers(env)
    if not configured(env) or not allowed:
        return []
    done = []
    for post_id, entry in load_state()["requests"].items():
        try:
            # 미디어를 보여주지 못한 요청(files_ok 거짓)의 반응은 승인으로 치지 않는다
            if not entry["files_ok"] or entry.get("decided") or not is_current(entry, store.get(post_id)):
                continue
            r = api(env, "reactions.get", http="GET", retries=2, channel=entry["channel"], timestamp=entry["ts"], full="true")
            found = decide(r["message"].get("reactions", []), allowed)
            if found:
                done.append(apply_decision(env, post_id, entry, *found))
        except FAILURES as e:
            if getattr(e, "code", None) == "message_not_found":
                put_request(post_id, None)  # 메시지가 지워졌으면 다음에 새로 요청한다
            log(f"{post_id} 승인 확인 실패: {mask(str(e), env)}")
    return done


# ---------------------------------------------------------------- 알림

def notify(env: Env, text: str, post_id: str = "") -> bool:
    """보냈으면 True. 예외를 올리지 않는다. 승인 요청이 있던 건은 그 스레드에 달고 채널에도 보인다."""
    if not configured(env):
        return False
    try:
        entry = load_state()["requests"].get(post_id)
        where = {"channel": entry["channel"], "thread_ts": entry["ts"], "reply_broadcast": "true"} if entry else {}
        post_message(env, clip(mask(text, env))[0], **where)
        return True
    except Exception as e:  # noqa: BLE001 - 알림 실패는 본 작업과 무관하다
        log(f"알림 실패: {mask(str(e), env)}")
        return False


def notify_once(env: Env, key: str, text: str, post_id: str = "") -> bool:
    """같은 key 는 한 번만. 이미 보냈거나 이번에 보냈으면 True."""
    try:
        if key in load_state()["alerts"]:
            return True
        if not notify(env, text, post_id):
            return False
        update_state(lambda s: {**s, "alerts": dict(
            sorted({**s["alerts"], key: store.now_iso()}.items(), key=lambda kv: kv[1])[-ALERTS_KEPT:])})
        return True
    except FAILURES as e:
        log(f"알림 기록 실패: {mask(str(e), env)}")
        return False
