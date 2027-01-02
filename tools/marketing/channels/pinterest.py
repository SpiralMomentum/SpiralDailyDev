"""Pinterest (API v5). 확인일 2027-01-01.

https://raw.githubusercontent.com/pinterest/api-description/main/v5/openapi.yaml  (v5.32.0: PinCreate, media, analytics, ai_disclosures)
https://developers.pinterest.com/docs/getting-started/set-up-authentication-and-authorization/  (refresh 60일, 갱신마다 새 토큰)
https://developers.pinterest.com/docs/key-concepts/access-tiers/ , /docs/developer-tools/sandbox/ (Trial 제한)
https://developers.pinterest.com/docs/work-with-organic-content-and-users/create-boards-and-pins/ (영상 핀 절차)
https://help.pinterest.com/en/business/article/pinterest-product-specs  (이미지 20MB, 영상 2GB·4초~15분, 제목 100·설명 800자)

로컬 이미지는 base64 로 보낸다. 영상은 등록 -> S3 업로드 -> 처리 확인 -> 핀 생성.
미확인: 영상 표지. 가이드는 cover_image_url 을 쓰라고 하고 OpenAPI 에는 cover_image_key_frame_time 도 있다. 후자를 쓴다 (실제 호출로 확인 못 함).
미확인: 여러 장 이미지(2~5장)는 OpenAPI 에 있으나 가이드는 일반 핀 형식을 이미지·영상으로 단순화했다고 적는다.
"""
from __future__ import annotations

import base64
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from channels import _oauth, _oauth_media as media
from common.hosting import is_url
from hub import rest
from hub.contract import Channel, ChannelError, Env, EnvKey, Post, Published, TokenInfo

PRODUCTION, SANDBOX = "https://api.pinterest.com/v5", "https://api-sandbox.pinterest.com/v5"
METRICS = ("IMPRESSION", "OUTBOUND_CLICK", "SAVE", "TOTAL_COMMENTS", "TOTAL_REACTIONS")


def base(env: Env) -> str:
    return {"": PRODUCTION, "production": PRODUCTION, "sandbox": SANDBOX}[_mode(env)]


def _mode(env: Env) -> str:
    mode = (env.get("MKT_PIN_MODE") or "").strip().lower()
    if mode not in ("", "production", "sandbox"):
        raise ChannelError("Pinterest: MKT_PIN_MODE 는 production 또는 sandbox")
    return mode


def _after_login(env: Env) -> tuple:
    """보드 ID 를 찾기 쉽게 목록을 보여준다. sandbox 에는 웹에서 만든 보드가 없으므로 비어 있으면 시험용 보드를 만든다."""
    token = env["MKT_PIN_ACCESS_TOKEN"]
    items = _boards(env, token)
    if not items and base(env) == SANDBOX:
        items = [_call(env, token, "POST", "boards", "시험용 보드 생성", json={"name": "marketing-hub sandbox"}).json()]
    return {}, {"boards": [{"id": b["id"], "name": b["name"]} for b in items], "next": "MKT_PIN_BOARD_ID 에 게시할 보드의 id 를 넣으세요"}


def _boards(env: Env, token: str, pages: int = 20) -> list:
    """sandbox 는 빈 페이지와 bookmark 를 함께 줄 수 있어 bookmark 가 끝날 때까지 읽는다."""
    found, mark = [], None
    for _ in range(pages):
        d = _call(env, token, "GET", "boards", "보드 목록", query={"page_size": 250, "bookmark": mark}, retries=2).json()
        found, mark = [*found, *(d.get("items") or [])], d.get("bookmark")
        if not mark:
            break
    return found


LOGIN = _oauth.Provider(
    id="pinterest", auth_url="https://www.pinterest.com/oauth/", token_url=lambda env: f"{base(env)}/oauth/token",
    scope="boards:read,boards:write,pins:read,pins:write,user_accounts:read", redirect_host="localhost",
    client_id_key="MKT_PIN_APP_ID", client_secret_key="MKT_PIN_APP_SECRET", basic_auth=True,
    code_params={"continuous_refresh": "true"}, access_key="MKT_PIN_ACCESS_TOKEN", refresh_key="MKT_PIN_REFRESH_TOKEN",
    expires_key="MKT_PIN_TOKEN_EXPIRES_AT", refresh_expires_key="MKT_PIN_REFRESH_EXPIRES_AT",
    marker_key="MKT_PIN_ENV_TOKEN_FINGERPRINT", after=_after_login)


# ---------------------------------------------------------------- 순수 함수

def render_text(post: Post) -> str:
    """핀 설명. 링크는 본문이 아니라 link 필드로 보낸다."""
    return media.compose(post.get("text", ""), media.hashtags(post.get("tags")))


def _media_errors(post: Post, path: str) -> list:
    if post.get("type") == "video":
        return media.video_errors("Pinterest", path, (".mp4", ".mov", ".m4v"), 2048 * media.MB, (4, 15 * 60))
    return [] if is_url(path) else media.image_errors("Pinterest", path, ("JPEG", "PNG"), 20 * media.MB)


def validate(post: Post) -> list:
    title, desc, link, paths = post.get("title", ""), render_text(post), post.get("link", ""), post.get("media") or ()
    return [e for e in (
        len(title) > 100 and f"Pinterest: 제목 {len(title)}자 > 100",
        len(desc) > 800 and f"Pinterest: 태그를 붙인 설명 {len(desc)}자 > 800",
        len(link) > 2048 and f"Pinterest: 링크 {len(link)}자 > 2048",
        len(media.option(post, "alt_text") or "") > 500 and "Pinterest: options.alt_text 500자 초과",
        len({is_url(m) for m in paths}) > 1 and "Pinterest: 이미지는 모두 로컬 파일이거나 모두 URL 이어야 함",
    ) if e] + [e for m in paths for e in _media_errors(post, m)]


def encoded(path: str) -> dict:
    return {"content_type": media.IMAGE_MIME[media.image_info(path)[0]], "data": base64.b64encode(Path(path).read_bytes()).decode()}


def image_source(paths: list) -> dict:
    if len(paths) == 1:
        return {"source_type": "image_url", "url": paths[0]} if is_url(paths[0]) else {"source_type": "image_base64", **encoded(paths[0])}
    return ({"source_type": "multiple_image_urls", "items": [{"url": m} for m in paths]} if is_url(paths[0])
            else {"source_type": "multiple_image_base64", "items": [encoded(m) for m in paths]})


def body(post: Post, board: str, source: Mapping[str, Any]) -> dict:
    fields = {"title": post.get("title"), "description": render_text(post), "link": post.get("link"),
              "alt_text": media.option(post, "alt_text"),
              "ai_disclosures": {"values": ["AI_MODIFIED"]} if post.get("ai_generated") else None}
    return {"board_id": board, **{k: v for k, v in fields.items() if v}, "media_source": dict(source)}


# ---------------------------------------------------------------- 부수효과

def _call(env: Env, token: str, method: str, path: str, label: str, **kw: Any) -> rest.Response:
    return rest.request(method, f"{base(env)}/{path}", label=f"Pinterest {label}", secrets=[token],
                        headers={"Authorization": f"Bearer {token}"}, **kw)


def _token(env: Env) -> str:
    return _oauth.access_token(LOGIN, env)


def _upload_video(env: Env, token: str, path: str, sleep: Callable[[float], None]) -> str:
    reg = _call(env, token, "POST", "media", "영상 등록", json={"media_type": "video"}).json()
    url = media.trusted(reg["upload_url"], ("amazonaws.com", "pinterest.com"), "Pinterest")
    rest.request("POST", url, label="Pinterest 영상 업로드", form=reg["upload_parameters"], files=[rest.file_part("file", path)],
                 timeout=600, secrets=[str(v) for v in reg["upload_parameters"].values() if len(str(v)) > 20])

    def fetch() -> tuple:
        state = _call(env, token, "GET", f"media/{reg['media_id']}", "영상 상태", retries=2, sleep=sleep).json().get("status")
        return {"succeeded": "done", "failed": "failed"}.get(state, "wait"), 5
    media.wait_ready(fetch, "Pinterest", sleep=sleep)
    return str(reg["media_id"])


def publish(env: Env, post: Post, sleep: Callable[[float], None] = time.sleep) -> Published:
    token, paths = _token(env), list(post["media"])
    source = ({"source_type": "video_id", "media_id": _upload_video(env, token, paths[0], sleep),
               "cover_image_key_frame_time": int(media.option(post, "cover_seconds", 0))}
              if post["type"] == "video" else image_source(paths))
    r = _call(env, token, "POST", "pins", "게시", json=body(post, env["MKT_PIN_BOARD_ID"], source), final=True, timeout=180)
    pid = _oauth.created(r, "Pinterest", lambda d: d["id"])
    return Published(pid, f"https://www.pinterest.com/pin/{pid}/", {"sandbox": True} if base(env) == SANDBOX else {})


def check(env: Env) -> Mapping[str, Any]:
    token = _token(env)
    me = _call(env, token, "GET", "user_account", "계정 조회", retries=2).json()
    board = _call(env, token, "GET", f"boards/{env['MKT_PIN_BOARD_ID']}", "보드 조회", retries=2).json()
    return {"username": me.get("username"), "account_type": me.get("account_type"), "board": board.get("name"),
            "mode": "sandbox" if base(env) == SANDBOX else "production"}


def delete(env: Env, media_id: str) -> None:
    _call(env, _token(env), "DELETE", f"pins/{int(media_id)}", "삭제")


def metrics(env: Env, media_id: str, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> Mapping[str, float]:
    """노출·클릭·저장은 최근 90일 합계 (API 조회 한도), 댓글·반응은 누적."""
    end = now().date()
    d = _call(env, _token(env), "GET", f"pins/{int(media_id)}/analytics", "통계", retries=2, query={
        "start_date": str(end - timedelta(days=89)), "end_date": str(end), "metric_types": ",".join(METRICS)}).json()
    row = d.get("all") or next(iter(d.values()), {})
    v = {**(row.get("summary_metrics") or {}), **(row.get("lifetime_metrics") or {})}
    names = {"views": "IMPRESSION", "clicks": "OUTBOUND_CLICK", "shares": "SAVE", "comments": "TOTAL_COMMENTS", "likes": "TOTAL_REACTIONS"}
    return {k: float(v[n]) for k, n in names.items() if v.get(n) is not None}


def token_info(env: Env) -> TokenInfo:
    return _oauth.rotating_token_info(LOGIN, env, "access token 30일, refresh token 60일. 60일 안에 한 번 이상 갱신하면 계속 유지됨")


CHANNEL = Channel(
    id="pinterest", label="Pinterest", types={"image": (1, 1), "carousel": (2, 5), "video": (1, 1)}, text_max=800, default_aspect="2x3",
    env=(EnvKey("MKT_PIN_APP_ID", "developers.pinterest.com > My apps > 앱 > App ID", secret=False),
         EnvKey("MKT_PIN_APP_SECRET", "같은 화면의 App secret key"),
         EnvKey("MKT_PIN_REFRESH_TOKEN", "`hub login pinterest` 가 저장"),
         EnvKey("MKT_PIN_BOARD_ID", "`hub login pinterest` 가 보여주는 보드 목록의 id", secret=False),
         EnvKey("MKT_PIN_ACCESS_TOKEN", "`hub login pinterest` 가 저장. 만료되면 자동 갱신", required=False),
         EnvKey("MKT_PIN_TOKEN_EXPIRES_AT", "자동 저장되는 access token 만료 시각", required=False, secret=False),
         EnvKey("MKT_PIN_REFRESH_EXPIRES_AT", "자동 저장되는 refresh token 만료 시각", required=False, secret=False),
         EnvKey("MKT_PIN_MODE", "Trial 승인 상태면 sandbox, Standard 승인 후 production", required=False, secret=False, default="production")),
    setup_url="https://developers.pinterest.com/apps/",
    setup_steps=(
        "Pinterest 비즈니스 계정을 만들고 게시할 보드를 하나 만든다.",
        "https://developers.pinterest.com/apps/ 에서 앱을 등록하고 Trial 승인을 기다린다 (공개된 개인정보처리방침 URL 필요).",
        "앱의 Configure 탭 > Redirect URIs 에 정확히 http://localhost:8765/callback 을 등록한다.",
        "MKT_PIN_APP_ID, MKT_PIN_APP_SECRET 을 .env 에 넣고, Trial 이면 MKT_PIN_MODE=sandbox 도 넣는다.",
        "`hub login pinterest` 를 실행하고, 출력된 보드 목록에서 id 를 골라 MKT_PIN_BOARD_ID 에 넣는다 "
        "(sandbox 에 보드가 없으면 시험용 보드를 자동으로 만든다).",
        "`hub check pinterest` 로 계정과 보드를 확인한다.",
        "Trial 에서 만든 핀과 보드는 본인에게만 보인다. 공개하려면 My apps > Upgrade 에서 OAuth 로그인 과정이 담긴 "
        "화면 녹화를 내고 Standard 승인을 받는다 (혼자 쓰는 앱도 필요, 터미널 녹화 가능).",
        "Standard 승인 후 MKT_PIN_MODE=production 으로 바꾸고 다시 로그인한다. sandbox 토큰과 보드는 production 에서 쓸 수 없다.",
    ),
    validate=validate, publish=publish, check=check, token_info=token_info,
    refresh=lambda env: _oauth.refresh(LOGIN, env), delete=delete, metrics=metrics)
