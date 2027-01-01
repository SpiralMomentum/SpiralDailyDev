"""X (API v2, OAuth 2.0 PKCE). 확인일 2027-01-01.

https://docs.x.com/x-api/posts/create-or-edit-post.md            (made_with_ai, media_ids 최대 20, Idempotency-Key)
https://docs.x.com/x-api/media/quickstart/media-upload-chunked.md (initialize/append/finalize/STATUS)
https://docs.x.com/x-api/media/quickstart/best-practices.md      (형식, 용량, 길이)
https://docs.x.com/fundamentals/counting-characters.md , twitter-text config/v3.json (가중 글자 수)
https://docs.x.com/x-api/getting-started/pricing.md              (게시 $0.015, URL 포함 $0.20, 삭제 $0.010)
https://docs.x.com/fundamentals/authentication/oauth-2-0/user-access-token.md
https://docs.x.com/fundamentals/authentication/oauth-2-0/oauth-1-0a-token-exchange.md (refresh token 은 1회용, 약 6개월)
https://docs.x.com/fundamentals/developer-apps.md                (콜백은 localhost 가 아니라 127.0.0.1)

수정: API 로 가능하다 (POST /2/tweets 의 edit_options.previous_post_id, X Premium 계정만, 수정하면 ID 가 바뀜).
      제한 시간은 문서끼리 다르다 (edit-posts.md 30분·5회, changelog 2025-10-03 1시간). 공통 규약에 수정이 없어 구현하지 않았다.
한 게시물에는 사진 여러 장, GIF 1개, 영상 1개 중 하나만 붙일 수 있다 (사진과 영상 혼합 불가).
"""
from __future__ import annotations

import re
import time
import unicodedata
from pathlib import Path
from typing import Any, Callable, Mapping

from channels import _oauth, _oauth_media as media
from hub import rest
from hub.contract import Channel, ChannelError, Env, EnvKey, Post, Published, TokenInfo

API = "https://api.x.com/2"
CHUNK = 4 * media.MB             # 조각당 최대 8MB
WEIGHTED_MAX = 280

LOGIN = _oauth.Provider(
    id="x", auth_url="https://x.com/i/oauth2/authorize", token_url=lambda env: f"{API}/oauth2/token",
    scope="tweet.read tweet.write users.read media offline.access", redirect_host="127.0.0.1",
    client_id_key="MKT_X_CLIENT_ID", client_secret_key="MKT_X_CLIENT_SECRET", secret_required=False, basic_auth=True,
    pkce=True, access_key="MKT_X_ACCESS_TOKEN", refresh_key="MKT_X_REFRESH_TOKEN",
    expires_key="MKT_X_TOKEN_EXPIRES_AT", marker_key="MKT_X_ENV_TOKEN_FINGERPRINT")


# ---------------------------------------------------------------- 순수 함수

# 스킴 없는 도메인도 X 가 링크로 바꾼다. 전체 TLD 목록 대신 흔한 것만 본다 (근사).
URL = re.compile(r"https?://[^\s]+|(?<![\w@.])(?:[a-z0-9-]+\.)+(?:com|net|org|io|app|dev|kr|co|me|ai|gg|ly|link|page|site|xyz)"
                 r"(?![\w-])(?:/[^\s]*)?", re.I)
_E = "(?:[\u203c-\u3299\U0001f000-\U0001faff]|[\u00a9\u00ae](?=\ufe0f))(?:\ufe0f|[\U0001f3fb-\U0001f3ff])*[\U000e0020-\U000e007f]*"
EMOJI = re.compile(f"[\U0001f1e6-\U0001f1ff]{{2}}|[0-9#*]\ufe0f?\u20e3|{_E}(?:\u200d{_E})*")
LIGHT = ((0, 4351), (8192, 8205), (8208, 8223), (8242, 8247))   # 가중치 1. 나머지는 2


def weighted_length(text: str) -> int:
    """URL 23, 이모지 묶음 2, 한글·한자 2, 라틴 1."""
    t = unicodedata.normalize("NFC", text)
    rest_, urls = URL.subn("", t)
    plain, emojis = EMOJI.subn("", rest_)
    return urls * 23 + emojis * 2 + sum(1 if any(a <= ord(c) <= b for a, b in LIGHT) else 2 for c in plain)


def with_link(post: Post) -> bool:
    return media.option(post, "include_link") is True


def render_text(post: Post) -> str:
    """링크는 options.include_link 가 true 일 때만 붙인다 (URL 이 있으면 요금이 $0.015 -> $0.20)."""
    return media.compose(post.get("text", ""), media.hashtags(post.get("tags")), post.get("link", "") if with_link(post) else "")


def _media_errors(post: Post, path: str) -> list:
    if post.get("type") == "video":
        return media.video_errors("X", path, (".mp4", ".mov", ".webm"), 512 * media.MB, (0.5, 20 * 60))
    gif = Path(path).suffix.lower() == ".gif"
    return media.image_errors("X", path, ("GIF",) if gif else ("JPEG", "PNG", "WEBP"), (15 if gif else 5) * media.MB) + (
        ["X: GIF 는 한 개만 단독으로 올릴 수 있음"] if gif and len(post["media"]) > 1 else [])


def validate(post: Post) -> list:
    text = render_text(post)
    n = weighted_length(text)
    return [e for e in (
        n > WEIGHTED_MAX and f"X: 가중 글자 수 {n} > {WEIGHTED_MAX} (한글·이모지 2, URL 23)",
        not with_link(post) and URL.search(text)
        and "X: 본문에 URL 이 있으면 건당 $0.20. 의도한 것이면 options.include_link: true 로 지정",
    ) if e] + [e for m in post.get("media") or () for e in _media_errors(post, m)]


def body(post: Post, media_ids: list) -> dict:
    return {"text": render_text(post), **({"media": {"media_ids": media_ids}} if media_ids else {}),
            **({"made_with_ai": True} if post.get("ai_generated") else {})}


def upload_kind(path: str) -> tuple:
    """(media_type, media_category)"""
    suffix = Path(path).suffix.lower()
    if suffix in media.VIDEO_MIME:
        return media.VIDEO_MIME[suffix], "tweet_video"
    fmt = (media.image_info(path) or ("",))[0]
    return media.IMAGE_MIME[fmt], "tweet_gif" if fmt == "GIF" else "tweet_image"


def processing(info: Mapping[str, Any] | None) -> tuple:
    state = (info or {}).get("state", "succeeded")
    return {"succeeded": "done", "failed": "failed"}.get(state, "wait"), (info or {}).get("check_after_secs", 1)


# ---------------------------------------------------------------- 부수효과

def _call(method: str, path: str, token: str, label: str, headers: Mapping[str, str] = {}, **kw: Any) -> rest.Response:
    return rest.request(method, f"{API}/{path}", label=f"X {label}", secrets=[token],
                        headers={"Authorization": f"Bearer {token}", **headers}, **kw)


def _token(env: Env) -> str:
    return _oauth.access_token(LOGIN, env)


def _upload(token: str, path: str, sleep: Callable[[float], None]) -> str:
    mime, category = upload_kind(path)
    size = Path(path).stat().st_size
    mid = str(_call("POST", "media/upload/initialize", token, "업로드 시작", retries=2, sleep=sleep,
                    json={"media_type": mime, "total_bytes": size, "media_category": category}).json()["data"]["id"])
    for i, start in enumerate(range(0, size, CHUNK)):
        _call("POST", f"media/upload/{mid}/append", token, f"업로드 {i + 1}번째 조각", retries=2, sleep=sleep, timeout=300,
              form={"segment_index": i}, files=[("media", "chunk", media.read_range(path, start, CHUNK), "application/octet-stream")])
    first = _call("POST", f"media/upload/{mid}/finalize", token, "업로드 완료").json()["data"].get("processing_info")
    pending = [first]   # 첫 확인은 finalize 응답을 쓴다

    def fetch() -> tuple:
        info = pending.pop() if pending else _call(
            "GET", "media/upload", token, "처리 상태", query={"command": "STATUS", "media_id": mid},
            retries=2, sleep=sleep).json()["data"].get("processing_info")
        return processing(info)
    media.wait_ready(fetch, "X", sleep=sleep)
    return mid


def publish(env: Env, post: Post, sleep: Callable[[float], None] = time.sleep) -> Published:
    token = _token(env)
    ids = [_upload(token, m, sleep) for m in post.get("media") or ()]
    # Idempotency-Key 는 앱에 켜져 있을 때만 적용된다. 그래서 자동 재시도는 하지 않는다
    r = _call("POST", "tweets", token, "게시", headers={"Idempotency-Key": post["id"]}, json=body(post, ids), final=True)
    pid = _oauth.created(r, "X", lambda d: d["data"]["id"])
    return Published(pid, f"https://x.com/i/web/status/{pid}")


def get_post(env: Env, post_id: str) -> dict:
    """단건 조회 (읽기 $0.005)."""
    d = _call("GET", f"tweets/{int(post_id)}", _token(env), "조회", retries=2,
              query={"tweet.fields": "created_at,public_metrics,edit_controls"}).json()
    if not d.get("data"):
        raise ChannelError("X 조회: 게시물이 없거나 삭제됨", status=404)
    return d["data"]


def list_posts(env: Env, limit: int = 10) -> list:
    """내 게시물 최신순 (본인 앱·본인 계정이면 건당 $0.001). API 허용 범위 5~100."""
    token = _token(env)
    me = _call("GET", "users/me", token, "계정 조회", retries=2).json()["data"]["id"]
    return _call("GET", f"users/{me}/tweets", token, "목록 조회", retries=2,
                 query={"max_results": min(max(limit, 5), 100), "tweet.fields": "created_at,public_metrics"}).json().get("data") or []


def check(env: Env) -> Mapping[str, Any]:
    d = _call("GET", "users/me", _token(env), "계정 조회", retries=2).json()["data"]
    return {"id": d["id"], "username": d["username"], "name": d["name"]}


def delete(env: Env, media_id: str) -> None:
    r = _call("DELETE", f"tweets/{int(media_id)}", _token(env), "삭제").json()
    if not (r.get("data") or {}).get("deleted"):
        raise ChannelError("X 삭제: 삭제되지 않음")


def metrics(env: Env, media_id: str) -> Mapping[str, float]:
    m = get_post(env, media_id).get("public_metrics") or {}
    shares = m.get("repost_count", m.get("retweet_count", 0)) + m.get("quote_count", 0)
    return {"views": m.get("impression_count", 0), "likes": m.get("like_count", 0),
            "comments": m.get("reply_count", 0), "shares": shares}


def token_info(env: Env) -> TokenInfo:
    return _oauth.rotating_token_info(LOGIN, env, "access token 2시간, refresh token 은 1회용이며 약 6개월. 갱신할 때마다 새 값이 저장됨")


CHANNEL = Channel(
    id="x", label="X", types={"text": (0, 0), "image": (1, 1), "carousel": (2, 20), "video": (1, 1)},
    text_max=WEIGHTED_MAX, own_length=True, default_aspect="16x9",
    env=(EnvKey("MKT_X_CLIENT_ID", "console.x.com > 앱 > Keys and tokens > OAuth 2.0 Client ID", secret=False),
         EnvKey("MKT_X_CLIENT_SECRET", "같은 화면의 Client Secret (앱 유형이 Native App 이면 없음)", required=False),
         EnvKey("MKT_X_REFRESH_TOKEN", "`hub login x` 가 저장. 1회용이라 갱신할 때마다 바뀜"),
         EnvKey("MKT_X_ACCESS_TOKEN", "`hub login x` 가 저장. 만료되면 자동 갱신", required=False),
         EnvKey("MKT_X_TOKEN_EXPIRES_AT", "자동 저장되는 access token 만료 시각", required=False, secret=False)),
    setup_url="https://console.x.com",
    setup_steps=(
        "게시할 X 계정으로 https://console.x.com 에 로그인해 개발자 계정을 만든다.",
        "크레딧을 충전하고 Spending limit 을 정한다. 게시 1건 $0.015, 본문에 URL 이 있으면 $0.20, 삭제 $0.010.",
        "앱을 만들고 User authentication settings 에서 OAuth 2.0 을 켠다. 앱 유형은 Native App 또는 Automated App, 권한은 Read and write.",
        "Callback URL 에 정확히 http://127.0.0.1:8765/callback 을 등록한다 (localhost 는 안 됨, 끝에 / 를 붙이지 않음).",
        "MKT_X_CLIENT_ID 를 .env 에 넣는다. Client Secret 이 발급되는 유형이면 MKT_X_CLIENT_SECRET 도 넣는다.",
        "`hub login x` 를 실행해 허용한 뒤 `hub check x` 로 계정을 확인한다.",
        "참고: refresh token 은 1회용이다. 같은 토큰을 두 컴퓨터나 CI 에 복사해 두면 먼저 갱신한 쪽만 살아남는다.",
        "참고: 링크는 options.include_link: true 일 때만 본문에 붙는다. 평소에는 프로필 링크를 쓴다.",
    ),
    validate=validate, publish=publish, check=check, token_info=token_info,
    refresh=lambda env: _oauth.refresh(LOGIN, env), delete=delete, metrics=metrics)
