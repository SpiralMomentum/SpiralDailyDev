"""YouTube (Data API v3). 확인일 2027-01-01.

https://developers.google.com/youtube/data/reference/rest/v3/videos/insert       (필드, 업로드 쿼터 100건/일)
https://developers.google.com/youtube/data/reference/rest/v3/videos              (제목·설명·태그 제한, containsSyntheticMedia)
https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol (재개 업로드)
https://developers.google.com/youtube/data/revision_history  (2026-11-02: 미검증 프로젝트의 비공개 잠금 정책 폐지)
https://developers.google.com/identity/protocols/oauth2/native-app               (루프백, PKCE)
https://developers.google.com/identity/protocols/oauth2      (동의 화면 Testing 상태의 refresh token 은 7일 만료)

설명 한도는 현재 참조 문서가 5,000자, 2016년 이전 개정 이력이 5000바이트로 적고 있다. 둘 다 만족하는 바이트 기준으로 검사한다.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Mapping

from channels import _oauth, _oauth_media as media
from hub import rest
from hub.contract import AmbiguousPublish, Channel, ChannelError, Env, EnvKey, Post, Published, TokenInfo

API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
CHUNK = 32 * media.MB            # 256KB 의 배수여야 한다
MAX_FAILURES = 5
PRIVACY = ("public", "unlisted", "private")

LOGIN = _oauth.Provider(
    id="youtube", auth_url="https://accounts.google.com/o/oauth2/v2/auth",
    token_url=lambda env: "https://oauth2.googleapis.com/token",
    scope="https://www.googleapis.com/auth/youtube.force-ssl",  # 업로드, 조회, 삭제를 모두 포함하는 단일 범위
    redirect_host="127.0.0.1", client_id_key="MKT_YT_CLIENT_ID", client_secret_key="MKT_YT_CLIENT_SECRET", pkce=True,
    auth_params={"access_type": "offline", "prompt": "consent"}, refresh_key="MKT_YT_REFRESH_TOKEN")


# ---------------------------------------------------------------- 순수 함수

def render_text(post: Post) -> str:
    """영상 설명. 태그는 본문이 아니라 snippet.tags 로 보낸다."""
    return media.compose(post.get("text", ""), post.get("link", ""))


def clean_tags(tags: Any) -> list:
    return [t for t in (str(t).strip().lstrip("#") for t in tags or ()) if t]


def tags_length(tags: list) -> int:
    """구분자 1자씩, 공백이 있는 태그는 따옴표 2자를 더한다."""
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(len(tags) - 1, 0)


def validate(post: Post) -> list:
    title, desc, tags = post.get("title", "").strip(), render_text(post), clean_tags(post.get("tags"))
    size, tag_size = len(desc.encode()), tags_length(tags)
    return [e for e in (
        not title and "YouTube: 제목(title) 필요",
        len(title) > 100 and f"YouTube: 제목 {len(title)}자 > 100",
        size > 5000 and f"YouTube: 설명 {size}바이트 > 5000 (한글 1자 = 3바이트)",
        tag_size > 500 and f"YouTube: 태그 합계 {tag_size}자 > 500",
        any(c in s for c in "<>" for s in (title, desc, *tags)) and "YouTube: 제목·설명·태그에 < > 사용 불가",
        media.option(post, "privacy", "public") not in PRIVACY and f"YouTube: options.privacy 는 {', '.join(PRIVACY)} 중 하나",
    ) if e] + [e for m in post.get("media") or ()
               for e in media.video_errors("YouTube", m, media.VIDEO_MIME, 256 * 1024 * media.MB, (0, float("inf")))]


def resource(post: Post) -> dict:
    snippet = {"title": post["title"].strip(), "description": render_text(post), "tags": clean_tags(post.get("tags")),
               "categoryId": media.option(post, "category_id"), "defaultLanguage": media.option(post, "language")}
    return {"snippet": {k: v for k, v in snippet.items() if v},
            "status": {"privacyStatus": media.option(post, "privacy", "public"),
                       "selfDeclaredMadeForKids": bool(media.option(post, "made_for_kids", False)),
                       "containsSyntheticMedia": bool(post.get("ai_generated"))}}


def next_offset(r: rest.Response) -> int:
    """308 응답의 Range: bytes=0-N -> N+1. 헤더가 없으면 아직 받은 것이 없다."""
    value = r.headers.get("range", "")
    return int(value.rpartition("-")[2]) + 1 if "-" in value else 0


# ---------------------------------------------------------------- 부수효과

def _token(env: Env) -> str:
    """Google refresh token 은 갱신해도 바뀌지 않으므로 저장할 것이 없다."""
    return _oauth.token_request(LOGIN, env, {"grant_type": "refresh_token",
                                             "refresh_token": env["MKT_YT_REFRESH_TOKEN"]})["access_token"]


def _call(method: str, path: str, token: str, label: str, **kw: Any) -> rest.Response:
    return rest.request(method, f"{API}/{path}", label=f"YouTube {label}", secrets=[token],
                        headers={"Authorization": f"Bearer {token}"}, **kw)


def _upload(session: str, token: str, path: str, ctype: str, sleep: Callable[[float], None]) -> rest.Response:
    """마지막 조각의 성공이 곧 게시다. 끊기면 세션 상태를 조회해 이어 올리므로 이중 게시가 생기지 않는다."""
    total = Path(path).stat().st_size
    auth = {"Authorization": f"Bearer {token}"}

    def status(last: bool) -> rest.Response:
        try:
            return rest.request("PUT", session, label="YouTube 업로드 상태", data=b"", ok=(200, 201, 308), retries=3,
                                sleep=sleep, secrets=[token, session], headers={**auth, "Content-Range": f"bytes */{total}"})
        except ChannelError as e:
            if last:
                raise AmbiguousPublish(f"{e} (영상이 올라갔을 수 있음)", status=e.status) from None
            raise

    offset = failures = 0
    while True:
        if failures >= MAX_FAILURES:
            raise (ChannelError("YouTube 영상 업로드: 진행되지 않아 중단 (게시 안 됨)", transient=True) if offset < total
                   else AmbiguousPublish("YouTube: 전체를 올렸으나 완료 응답을 받지 못함"))
        chunk = media.read_range(path, offset, CHUNK)
        last = offset + len(chunk) >= total
        try:
            if not chunk:   # 모두 받았지만 아직 마무리 중
                raise AmbiguousPublish("완료 대기", transient=True)
            r = rest.request("PUT", session, label="YouTube 영상 업로드", data=chunk, ok=(200, 201, 308), timeout=600,
                             final=last, secrets=[token, session],
                             headers={**auth, "Content-Type": ctype,
                                      "Content-Range": f"bytes {offset}-{offset + len(chunk) - 1}/{total}"})
        except ChannelError as e:
            if not e.transient:
                raise
            sleep(2 ** failures)
            r = status(last)
        if r.status in (200, 201):
            return r
        moved = next_offset(r)
        failures = 0 if moved > offset else failures + 1
        offset = moved


def publish(env: Env, post: Post, sleep: Callable[[float], None] = time.sleep) -> Published:
    token, path = _token(env), post["media"][0]
    ctype = media.VIDEO_MIME[Path(path).suffix.lower()]
    notify = media.option(post, "notify_subscribers", True)
    start = rest.request("POST", UPLOAD, label="YouTube 업로드 시작", retries=2, sleep=sleep, secrets=[token],
                         query={"uploadType": "resumable", "part": "snippet,status", "notifySubscribers": str(bool(notify)).lower()},
                         headers={"Authorization": f"Bearer {token}", "X-Upload-Content-Type": ctype,
                                  "X-Upload-Content-Length": str(Path(path).stat().st_size)}, json=resource(post))
    session = media.trusted(start.headers.get("location", ""), ("googleapis.com",), "YouTube 업로드 시작")
    done = _upload(session, token, path, ctype, sleep)
    vid = _oauth.created(done, "YouTube", lambda d: d["id"])
    return Published(vid, f"https://www.youtube.com/watch?v={vid}",
                     {"privacy": (done.json().get("status") or {}).get("privacyStatus")})


def check(env: Env) -> Mapping[str, Any]:
    items = _call("GET", "channels", _token(env), "채널 조회", query={"part": "snippet,statistics", "mine": "true"},
                  retries=2).json().get("items") or []
    if not items:
        raise ChannelError("YouTube: 이 Google 계정에 채널이 없음. 채널을 만든 뒤 다시 로그인하세요")
    return {"id": items[0]["id"], "name": items[0]["snippet"]["title"],
            "subscribers": items[0].get("statistics", {}).get("subscriberCount")}


def token_info(env: Env) -> TokenInfo:
    return TokenInfo(None, "access token 은 게시할 때마다 자동 발급. refresh token 은 동의 화면이 In production 이면 정해진 만료가 "
                           "없고, Testing 이면 7일 뒤 만료")


def delete(env: Env, media_id: str) -> None:
    _call("DELETE", "videos", _token(env), "삭제", query={"id": media_id})


def metrics(env: Env, media_id: str) -> Mapping[str, float]:
    items = _call("GET", "videos", _token(env), "통계", query={"part": "statistics", "id": media_id}, retries=2).json().get("items")
    if not items:
        raise ChannelError("YouTube 통계: 영상을 찾을 수 없음", status=404)
    names = {"views": "viewCount", "likes": "likeCount", "comments": "commentCount"}
    return {k: float(items[0]["statistics"][v]) for k, v in names.items() if v in items[0].get("statistics", {})}


CHANNEL = Channel(
    id="youtube", label="YouTube", types={"video": (1, 1)}, text_max=5000, default_aspect="9x16",
    env=(EnvKey("MKT_YT_CLIENT_ID", "Google Cloud Console > Google 인증 플랫폼 > 클라이언트 (유형: 데스크톱 앱)", secret=False),
         EnvKey("MKT_YT_CLIENT_SECRET", "같은 클라이언트의 보안 비밀번호"),
         EnvKey("MKT_YT_REFRESH_TOKEN", "`hub login youtube` 가 저장")),
    setup_url="https://console.cloud.google.com/auth/clients",
    setup_steps=(
        "YouTube 에서 채널을 만든다 (브랜드 채널이면 로그인할 때 그 채널을 고른다).",
        "https://console.cloud.google.com 에서 프로젝트를 만들고 YouTube Data API v3 를 사용 설정한다.",
        "Google 인증 플랫폼 > 대상(Audience) 에서 사용자 유형 External 로 만들고 '앱 게시'를 눌러 In production 으로 바꾼다. "
        "Testing 상태로 두면 로그인이 7일마다 만료된다.",
        "클라이언트 > 클라이언트 만들기 > '데스크톱 앱'. 리디렉션 URI 는 등록하지 않아도 된다 (http://127.0.0.1:8765/callback 을 자동 사용).",
        "MKT_YT_CLIENT_ID, MKT_YT_CLIENT_SECRET 을 .env 에 넣는다.",
        "`hub login youtube` 실행. '확인되지 않은 앱' 경고가 나오면 고급 > 이동을 눌러 본인 계정으로 허용한다.",
        "`hub check youtube` 로 채널 이름을 확인한다.",
        "참고: 감사받지 않은 프로젝트의 업로드를 비공개로 잠그던 정책은 2026-11-02 에 폐지되어 공개로 올릴 수 있다. "
        "업로드는 프로젝트당 하루 100건이다.",
        "참고: 설명의 URL 이 클릭되려면 채널 인증(또는 고급 기능)이 필요하다: https://www.youtube.com/verify",
    ),
    validate=validate, publish=publish, check=check, token_info=token_info, delete=delete, metrics=metrics)
