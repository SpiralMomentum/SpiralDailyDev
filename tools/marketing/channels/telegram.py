"""Telegram 채널 게시 (Bot API).

확인한 문서 (2027-01-01):
- https://core.telegram.org/bots/api : sendMessage(1~4096자), sendPhoto(10MB, 가로+세로 10000 이하, 비율 20 이하),
  sendVideo(MPEG4, 50MB), sendMediaGroup(2~10), 캡션 0~1024자, URL 전송은 사진 5MB/그 외 20MB,
  deleteMessage(s)(전송 48시간 이내), ResponseParameters.retry_after
- https://core.telegram.org/bots/faq : 같은 채팅에는 초당 1건 이하
- https://core.telegram.org/api/links : t.me/c/<channel>/<id>
멱등 키는 문서에 없다. 결과가 불명확하면 사람이 채널을 확인해야 한다.
미확인: 글자 수 단위(UTF-16 으로 엄격하게 센다), 허용 사진 형식 목록(JPEG, PNG 만 받는다),
앨범에서 첫 항목의 캡션만 앨범 설명으로 보이는 동작.
"""
from __future__ import annotations

import json
import re
from pathlib import PurePosixPath
from typing import Any, Mapping, Optional
from urllib.parse import urlsplit

from channels import _simple as s
from hub import rest
from hub.contract import Channel, ChannelError, Env, EnvKey, Post, Published, TokenInfo

API = "https://api.telegram.org"
TEXT_MAX, CAPTION_MAX = 4096, 1024
RULES = {"image": s.Rule(("image/jpeg", "image/png"), 10_000_000), "video": s.Rule(("video/mp4",), 50_000_000)}
BOTH = ("image", "video")


def render_text(post: Post) -> str:
    return s.compose(post)


def _photo_error(m: str) -> Optional[str]:
    """sendPhoto 의 크기·비율 제한. 사진이 아니거나 URL 이면 None."""
    if s.is_url(m):
        return None
    with open(m, "rb") as f:
        if not s.sniff(f.read(32)).startswith("image/"):
            return None
    size = s.image_size(m)
    if size is None:
        return "이미지를 읽을 수 없음"
    return (f"가로+세로 {sum(size)} > 10000" if sum(size) > 10_000
            else "가로세로 비율이 20을 넘음" if max(size) > 20 * min(size) else None)


def validate(post: Post) -> list:
    limit = CAPTION_MAX if post.get("media") else TEXT_MAX
    size = s.utf16_len(render_text(post))
    errs = s.media_errors(post, "Telegram", s.rules_for(post, RULES, BOTH))
    photo = [] if errs else [(i, _photo_error(m)) for i, m in enumerate(post.get("media") or [], 1)]
    over = [f"Telegram: 링크·태그 포함 {'캡션' if post.get('media') else '본문'} {size}자 > {limit}"] if size > limit else []
    return over + errs + [f"Telegram: 미디어 {i} {e}" for i, e in photo if e]


# ---------------------------------------------------------------- 호출

def _token(env: Env) -> str:
    return s.setting(env, "MKT_TG_BOT_TOKEN", r"\d+:[\w-]+", "123456:ABC... 형태여야 함")


def _chat(env: Env) -> str:
    return s.setting(env, "MKT_TG_CHAT_ID", r"@\w+|-?\d+", "@채널이름 또는 -100 으로 시작하는 숫자여야 함")


def _call(env: Env, method: str, form: Mapping[str, Any], *, files: tuple = (), final: bool = False, retries: int = 0) -> Any:
    token, label = _token(env), f"Telegram {method}"
    r = rest.request("POST", f"{API}/bot{token}/{method}", label=label, form=form, files=files, final=final, retries=retries,
                     ok=(*range(200, 300), *range(400, 500)), timeout=300 if files else 60, secrets=[token])
    body = s.parsed(r, label, need=("ok",) if r.status < 300 else (), final=final)
    if r.status < 300:
        return body["result"]
    # 대기 시간은 헤더가 아니라 본문 parameters.retry_after 로 온다
    raise ChannelError(f"{label}: HTTP {r.status} {str(body.get('description', '')).replace(token, '***')[:300]}",
                       status=r.status, code=body.get("error_code"), transient=r.status == 429,
                       retry_after=(body.get("parameters") or {}).get("retry_after"))


def _guess_kind(url: str) -> str:
    return "video" if PurePosixPath(urlsplit(url).path).suffix.lower() in (".mp4", ".mov", ".m4v") else "image"


def _item(m: str, i: int, post: Post) -> tuple:
    """(kind, 전송 값, 첨부 파일 목록, 영상 크기). URL 은 Telegram 이 직접 가져간다."""
    if s.is_url(m):
        return (post["type"] if post["type"] in BOTH else _guess_kind(m)), m, (), {}
    b = s.load(m, i, "Telegram", s.rules_for(post, RULES, BOTH))
    size = s.blob_size(b) if b.kind == "video" else None
    return (b.kind, f"attach://file{i}", ((f"file{i}", b.name, b.data, b.mime),),
            {"width": size[0], "height": size[1]} if size else {})


def _send_text(env: Env, post: Post, chat: str) -> list:
    return [_call(env, "sendMessage", {"chat_id": chat, "text": render_text(post)}, final=True)]


def _send_one(env: Env, post: Post, chat: str) -> list:
    kind, value, files, size = _item(post["media"][0], 0, post)
    method, field = {"image": ("sendPhoto", "photo"), "video": ("sendVideo", "video")}[kind]
    extra = {**size, "supports_streaming": "true"} if kind == "video" else {}
    return [_call(env, method, {"chat_id": chat, "caption": render_text(post) or None, field: value, **extra},
                  files=files, final=True)]


def _send_group(env: Env, post: Post, chat: str) -> list:
    items = [_item(m, i, post) for i, m in enumerate(post["media"])]
    caption = render_text(post)
    media = [{"type": {"image": "photo", "video": "video"}[kind], "media": value, **size,
              **({"caption": caption} if i == 0 and caption else {})} for i, (kind, value, _, size) in enumerate(items)]
    return _call(env, "sendMediaGroup", {"chat_id": chat, "media": json.dumps(media, ensure_ascii=False)},
                 files=tuple(f for it in items for f in it[2]), final=True)


SENDERS = {"text": _send_text, "image": _send_one, "video": _send_one, "carousel": _send_group}


def permalink(message: Mapping[str, Any]) -> Optional[str]:
    chat = message.get("chat") or {}
    cid = str(chat.get("id", ""))
    base = (f"https://t.me/{chat['username']}" if chat.get("username")
            else f"https://t.me/c/{cid[4:]}" if re.fullmatch(r"-100\d+", cid) else None)
    return f"{base}/{message['message_id']}" if base else None


def publish(env: Env, post: Post) -> Published:
    """media_id 는 메시지 번호. 앨범은 쉼표로 잇는다."""
    sent = SENDERS[post["type"]](env, post, _chat(env))
    return Published(",".join(str(m["message_id"]) for m in sent), permalink(sent[0]))


def check(env: Env) -> Mapping[str, Any]:
    chat_id = _chat(env)
    me = _call(env, "getMe", {}, retries=2)
    chat = _call(env, "getChat", {"chat_id": chat_id}, retries=2)
    member = _call(env, "getChatMember", {"chat_id": chat_id, "user_id": me["id"]}, retries=2)
    can_post = member["status"] == "creator" or (
        bool(member.get("can_post_messages")) if chat.get("type") == "channel" else member["status"] != "left")
    return {"bot": me.get("username"), "chat": chat.get("title") or chat.get("username"), "chat_type": chat.get("type"),
            "can_post": can_post}


def delete(env: Env, media_id: str) -> None:
    ids = [int(x) for x in media_id.split(",")]
    _call(env, "deleteMessages", {"chat_id": _chat(env), "message_ids": json.dumps(ids)})


CHANNEL = Channel(
    id="telegram", label="Telegram",
    types={"text": (0, 0), "image": (1, 1), "carousel": (2, 10), "video": (1, 1)}, text_max=TEXT_MAX,
    env=(EnvKey("MKT_TG_BOT_TOKEN", "Telegram 앱의 @BotFather 에서 /newbot 으로 발급"),
         EnvKey("MKT_TG_CHAT_ID", "공개 채널의 @이름 또는 -100 으로 시작하는 채널 번호", secret=False)),
    setup_url="https://t.me/BotFather",
    setup_steps=("Telegram 에서 @BotFather 를 열고 /newbot 을 보내 봇을 만든 뒤 토큰을 MKT_TG_BOT_TOKEN 에 넣는다",
                 "새 채널을 공개로 만들고 @이름을 정해 MKT_TG_CHAT_ID 에 @ 를 포함해 넣는다",
                 "채널 관리자에 봇을 추가하고 메시지 게시 권한을 켠다",
                 "python -m hub check telegram 을 실행해 can_post 가 true 인지 확인한다"),
    validate=validate, publish=publish, check=check, delete=delete,
    token_info=lambda env: TokenInfo(None, "만료 없음. @BotFather 에서 재발급하면 이전 토큰은 무효"),
)
