"""Mastodon 게시.

확인한 문서 (2027-01-01):
- https://docs.joinmastodon.org/methods/statuses/ : Idempotency-Key(최대 1시간 보관), visibility, 삭제, 공개 글은 토큰 없이 조회
- https://docs.joinmastodon.org/methods/media/ : POST /api/v2/media (200 완료, 202 처리 중), GET /api/v1/media/:id (206 처리 중)
- https://docs.joinmastodon.org/entities/Instance/ : configuration 의 글자 수·용량 제한 (인스턴스마다 다름)
- https://docs.joinmastodon.org/user/posting/ : 기본 500자, URL 은 길이와 무관하게 23자, 이미지 4개 또는 영상 1개
- https://docs.joinmastodon.org/methods/accounts/#verify_credentials : 권한 profile 또는 read:accounts
- https://docs.joinmastodon.org/client/intro/ : 본문은 JSON 도 가능
validate 는 기본 인스턴스 값으로 검사한다. 실제 값은 check 가 보여준다.
미확인: spoiler_text 가 글자 수에 포함되는지(포함해서 센다), 토큰 만료 정책(문서에 만료 언급 없음).
"""
from __future__ import annotations

import re
import time
from typing import Any, Mapping

from channels import _simple as s
from hub import rest
from hub.contract import Channel, ChannelError, Env, EnvKey, Post, Published, TokenInfo

TEXT_MAX, URL_LEN, ALT_MAX, PIXELS_MAX = 500, 23, 1500, 33_177_600
RULES = {"image": s.Rule(("image/jpeg", "image/png", "image/webp"), 16_777_216),
         "video": s.Rule(("video/mp4", "video/quicktime", "video/webm"), 103_809_024)}
VISIBILITY = ("public", "unlisted", "private")
POLL_SECONDS, POLL_MAX = 3, 200


def render_text(post: Post) -> str:
    return s.compose(post)


def counted_length(text: str) -> int:
    return len(text) - sum(end - start - URL_LEN for start, end in s.url_spans(text))


def _pixel_errors(post: Post) -> list:
    sizes = ((i, s.image_size(m)) for i, m in enumerate(post.get("media") or [], 1)
             if post.get("type") != "video" and not s.is_url(m))
    return [f"Mastodon: 미디어 {i} " + ("이미지를 읽을 수 없음" if size is None else f"{size[0] * size[1]:,}픽셀 > {PIXELS_MAX:,}")
            for i, size in sizes if size is None or size[0] * size[1] > PIXELS_MAX]


def validate(post: Post) -> list:
    opt = s.options(post)
    size = counted_length(render_text(post)) + len(opt.get("spoiler_text") or "")
    errs = s.media_errors(post, "Mastodon", s.rules_for(post, RULES))
    return [e for e in (
        size > TEXT_MAX and f"Mastodon: 링크(23자)·태그 포함 {size}자 > {TEXT_MAX}",
        opt.get("visibility", "public") not in VISIBILITY and f"Mastodon: options.visibility 는 {', '.join(VISIBILITY)} 중 하나",
    ) if e] + (errs or _pixel_errors(post)) + s.alt_errors(post, "Mastodon", ALT_MAX)


def _base(env: Env) -> str:
    hint = "mastodon.social 또는 https://mastodon.social 형태여야 함"
    host = s.setting(env, "MKT_MASTODON_BASE", r"(?:https://)?[A-Za-z0-9.-]+\.[A-Za-z0-9-]+(?::\d+)?/?", hint)
    return "https://" + re.sub(r"^https://|/$", "", host)


def _call(env: Env, method: str, path: str, *, headers: Mapping[str, str] = {}, **kw: Any) -> rest.Response:
    token = s.setting(env, "MKT_MASTODON_TOKEN")
    return rest.request(method, _base(env) + path, headers={"Authorization": f"Bearer {token}", **headers}, secrets=[token], **kw)


def _wait(env: Env, media_id: str) -> None:
    label = "Mastodon 미디어 처리"
    for _ in range(POLL_MAX):
        if _call(env, "GET", f"/api/v1/media/{media_id}", label=label, ok=(200, 206), retries=2).status == 200:
            return
        time.sleep(POLL_SECONDS)
    raise ChannelError(f"{label}: {POLL_SECONDS * POLL_MAX}초 안에 끝나지 않음", transient=True)


def _upload(env: Env, blob: s.Blob, alt: str) -> str:
    label = "Mastodon 미디어 업로드"
    r = _call(env, "POST", "/api/v2/media", label=label, form={"description": alt or None},
              files=[("file", blob.name, blob.data, blob.mime)], timeout=600, retries=2)
    media_id = str(s.parsed(r, label, need=("id",))["id"])
    if r.status == 202:
        _wait(env, media_id)
    return media_id


def payload(post: Post, media_ids: list) -> dict:
    opt = s.options(post)
    body = {"status": render_text(post), "visibility": opt.get("visibility", "public"), "language": s.language(post),
            "media_ids": media_ids, "spoiler_text": opt.get("spoiler_text"), "sensitive": opt.get("sensitive")}
    return {k: v for k, v in body.items() if v not in (None, [], "")}


def publish(env: Env, post: Post) -> Published:
    blobs = [s.load(m, i, "Mastodon", s.rules_for(post, RULES)) for i, m in enumerate(post.get("media") or [])]
    ids = [_upload(env, b, a) for b, a in zip(blobs, s.alts(post))]
    label = "Mastodon 게시"
    r = _call(env, "POST", "/api/v1/statuses", label=label, json=payload(post, ids), final=True,
              headers={"Idempotency-Key": post["id"]})
    data = s.parsed(r, label, need=("id",), final=True)
    return Published(str(data["id"]), data.get("url"))


def check(env: Env) -> Mapping[str, Any]:
    me = s.parsed(_call(env, "GET", "/api/v1/accounts/verify_credentials", label="Mastodon 계정 조회", retries=2),
                  "Mastodon 계정 조회", need=("id",))
    conf = s.parsed(_call(env, "GET", "/api/v2/instance", label="Mastodon 인스턴스 조회", retries=2),
                    "Mastodon 인스턴스 조회").get("configuration") or {}
    return {"account": me.get("acct"), "url": me.get("url"),
            "max_characters": (conf.get("statuses") or {}).get("max_characters"),
            "max_media_attachments": (conf.get("statuses") or {}).get("max_media_attachments"),
            "image_size_limit": (conf.get("media_attachments") or {}).get("image_size_limit"),
            "video_size_limit": (conf.get("media_attachments") or {}).get("video_size_limit")}


def delete(env: Env, media_id: str) -> None:
    _call(env, "DELETE", f"/api/v1/statuses/{int(media_id)}", label="Mastodon 삭제")


def metrics(env: Env, media_id: str) -> Mapping[str, float]:
    """공개 글은 토큰 없이 조회할 수 있어 read 권한을 요구하지 않는다."""
    label = "Mastodon 지표"
    d = s.parsed(rest.request("GET", f"{_base(env)}/api/v1/statuses/{int(media_id)}", label=label, retries=2), label, need=("id",))
    return {"likes": d.get("favourites_count", 0), "comments": d.get("replies_count", 0), "shares": d.get("reblogs_count", 0)}


CHANNEL = Channel(
    own_length=True,
    id="mastodon", label="Mastodon",
    types={"text": (0, 0), "image": (1, 1), "carousel": (2, 4), "video": (1, 1)}, text_max=TEXT_MAX,
    env=(EnvKey("MKT_MASTODON_BASE", "가입한 인스턴스 주소 (예: https://mastodon.social)", secret=False),
         EnvKey("MKT_MASTODON_TOKEN", "인스턴스의 환경설정 > 개발 > 새 애플리케이션 > 액세스 토큰")),
    setup_url="https://joinmastodon.org/servers",
    setup_steps=("인스턴스를 고른다. 홍보 글과 자동 게시를 허용하는지 서버 규칙을 먼저 확인한다",
                 "가입 후 이메일을 인증하고 인스턴스 주소를 MKT_MASTODON_BASE 에 넣는다",
                 "환경설정 > 개발 > 새 애플리케이션에서 권한 profile, write:statuses, write:media 를 켜고 저장한다",
                 "만든 애플리케이션을 열어 액세스 토큰을 MKT_MASTODON_TOKEN 에 넣는다",
                 "python -m hub check mastodon 으로 계정과 인스턴스의 글자 수 제한을 확인한다"),
    validate=validate, publish=publish, check=check, delete=delete, metrics=metrics,
    token_info=lambda env: TokenInfo(None, "문서에 만료 언급 없음. 애플리케이션을 지우거나 토큰을 재발급하면 무효"),
)
