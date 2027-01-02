"""Discord 채널 게시 (Incoming Webhook).

확인한 문서 (2027-01-01, 공식 저장소 github.com/discord/discord-api-docs 의 원문):
- https://docs.discord.com/developers/resources/webhook : Execute(wait=true, content 2000자), Get with Token, Delete Message
- https://docs.discord.com/developers/resources/message : allowed_mentions, attachments[].description(1024자)
- https://docs.discord.com/developers/reference#uploading-files : files[n] + payload_json, 파일당 기본 20 MiB
Webhook 실행에는 nonce/멱등 키가 없다. 결과가 불명확하면 사람이 채널을 확인해야 한다.
미확인: 메시지당 첨부 최대 개수(10으로 제한), 글자 수 단위(UTF-16 으로 엄격하게 센다), 메시지 링크 주소 형식.
Discord 에는 해시태그가 없어 tags 는 본문에 넣지 않는다.
"""
from __future__ import annotations

import json
from typing import Any, Mapping, Optional

from channels import _simple as s
from hub import rest
from hub.contract import Channel, Env, EnvKey, Post, Published, TokenInfo

TEXT_MAX, ALT_MAX = 2000, 1024
LIMIT = 20 * 1024 * 1024
RULES = {"image": s.Rule(("image/jpeg", "image/png", "image/gif", "image/webp"), LIMIT),
         "video": s.Rule(("video/mp4", "video/quicktime", "video/webm"), LIMIT)}
BOTH = ("image", "video")


def render_text(post: Post) -> str:
    return s.compose(post, tags=False)


def validate(post: Post) -> list:
    size = s.utf16_len(render_text(post))
    return ([f"Discord: 링크 포함 본문 {size}자 > {TEXT_MAX}"] if size > TEXT_MAX else []) \
        + s.media_errors(post, "Discord", s.rules_for(post, RULES, BOTH)) + s.alt_errors(post, "Discord", ALT_MAX)


def _hook(env: Env) -> str:
    return s.setting(env, "MKT_DISCORD_WEBHOOK",
                     r"https://(?:\w+\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/[\w-]+",
                     "https://discord.com/api/webhooks/<번호>/<토큰> 형태여야 함")


def _call(env: Env, method: str, path: str = "", **kw: Any) -> rest.Response:
    url = _hook(env)
    return rest.request(method, url + path, secrets=[url, url.rsplit("/", 1)[1]], **kw)


def _info(env: Env) -> Mapping[str, Any]:
    label = "Discord webhook 조회"
    return s.parsed(_call(env, "GET", label=label, retries=2), label, need=("id",))


def payload(post: Post, blobs: list) -> dict:
    """멘션은 모두 끈다 (@everyone 이 본문에 있어도 알림이 가지 않는다)."""
    files = [{"id": i, "filename": b.name, **({"description": a} if a else {})}
             for i, (b, a) in enumerate(zip(blobs, s.alts(post)))]
    return {"content": render_text(post), "allowed_mentions": {"parse": []}, **({"attachments": files} if files else {})}


def permalink(guild: Optional[str], channel: Optional[str], message: str) -> Optional[str]:
    return f"https://discord.com/channels/{guild}/{channel}/{message}" if guild and channel else None


def publish(env: Env, post: Post) -> Published:
    info = _info(env)   # 서버 번호는 게시 응답에 없어 먼저 조회한다. webhook 이 유효한지도 여기서 걸러진다
    blobs = [s.load(m, i, "Discord", s.rules_for(post, RULES, BOTH)) for i, m in enumerate(post.get("media") or [])]
    body = payload(post, blobs)
    sent = ({"form": {"payload_json": json.dumps(body, ensure_ascii=False)},
             "files": [(f"files[{i}]", b.name, b.data, b.mime) for i, b in enumerate(blobs)]} if blobs else {"json": body})
    label = "Discord 게시"
    msg = s.parsed(_call(env, "POST", label=label, query={"wait": "true"}, timeout=300 if blobs else 60, final=True, **sent),
                   label, need=("id",), final=True)
    return Published(str(msg["id"]), permalink(info.get("guild_id"), msg.get("channel_id") or info.get("channel_id"), msg["id"]))


def check(env: Env) -> Mapping[str, Any]:
    info = _info(env)
    return {"name": info.get("name"), "channel_id": info.get("channel_id"), "guild_id": info.get("guild_id")}


def delete(env: Env, media_id: str) -> None:
    """이 webhook 이 만든 메시지만 지울 수 있다."""
    _call(env, "DELETE", f"/messages/{int(media_id)}", label="Discord 삭제")


CHANNEL = Channel(
    id="discord", label="Discord",
    types={"text": (0, 0), "image": (1, 1), "carousel": (2, 10), "video": (1, 1)}, text_max=TEXT_MAX,
    env=(EnvKey("MKT_DISCORD_WEBHOOK", "Discord 채널 편집 > 연동 > 웹후크 > 웹후크 URL 복사 (URL 자체가 비밀)"),),
    setup_url="https://discord.com/channels/@me",
    setup_steps=("Discord 에서 본인 서버를 만들고 공지용 텍스트 채널을 정한다",
                 "채널 편집 > 연동 > 웹후크에서 새 웹후크를 만들고 게시될 이름과 아이콘을 정한다",
                 "웹후크 URL 을 복사해 MKT_DISCORD_WEBHOOK 에 넣는다. URL 을 아는 사람은 누구나 게시할 수 있으니 공유하지 않는다",
                 "python -m hub check discord 로 채널이 맞는지 확인한다"),
    default_aspect="16x9", validate=validate, publish=publish, check=check, delete=delete,
    token_info=lambda env: TokenInfo(None, "만료 없음. 웹후크를 삭제하면 무효"),
)
