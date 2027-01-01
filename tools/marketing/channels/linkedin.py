"""LinkedIn 개인 프로필 (Posts API). 확인일 2027-01-01.

https://learn.microsoft.com/en-us/linkedin/marketing/versioning       (최신 202611. 버전은 최소 1년 지원, 202601 은 2027-01-15 종료)
https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api
https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/images-api , videos-api , multiimage-post-api
https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/little-text-format  (예약 문자)
https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/vector-asset-api    (PUT 업로드: 이미지는 토큰 필요, 영상은 불가)
https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow , token-introspection
https://learn.microsoft.com/en-us/linkedin/shared/authentication/sample-applications                 (http://localhost 리디렉션)
https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/sign-in-with-linkedin-v2 (userinfo)

PKCE 는 LinkedIn 담당자가 앱별로 켜 줘야 해서 쓰지 않는다 (client secret + state 사용).
미확인: Posts API commentary 최대 길이는 현행 문서에 숫자가 없다. 구 UGC Post API 문서의 3000자를 적용한다.
미확인: w_member_social 만으로 영상 처리 상태를 조회할 수 있는지. 403 이면 조회 없이 게시한다 (문서상 비동기 게시됨).
조회수·반응 조회는 승인제 권한(r_member_social)이 필요해 metrics 를 지원하지 않는다.
"""
from __future__ import annotations

import re
import time
import urllib.parse
from datetime import timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from channels import _oauth, _oauth_media as media
from hub import rest
from hub.contract import AmbiguousPublish, Channel, ChannelError, Env, EnvKey, Post, Published, TokenInfo

API = "https://api.linkedin.com"
VERSION = "202611"
URN = re.compile(r"^urn:li:(person|organization):[A-Za-z0-9_-]+$")
MAX_PIXELS = 36_152_320


def _after_login(env: Env) -> tuple:
    return {"MKT_LINKEDIN_AUTHOR_URN": _author({**env, "MKT_LINKEDIN_AUTHOR_URN": ""})}, {}


LOGIN = _oauth.Provider(
    id="linkedin", auth_url="https://www.linkedin.com/oauth/v2/authorization",
    token_url=lambda env: "https://www.linkedin.com/oauth/v2/accessToken", scope="openid profile w_member_social",
    redirect_host="localhost", client_id_key="MKT_LINKEDIN_CLIENT_ID", client_secret_key="MKT_LINKEDIN_CLIENT_SECRET",
    access_key="MKT_LINKEDIN_TOKEN", expires_key="MKT_LINKEDIN_TOKEN_EXPIRES_AT", after=_after_login)


# ---------------------------------------------------------------- 순수 함수

def render_text(post: Post) -> str:
    """article 은 링크가 카드로 붙으므로 본문에 넣지 않는다."""
    return media.compose(post.get("text", ""), media.hashtags(post.get("tags")),
                         "" if post.get("type") == "article" else post.get("link", ""))


def escape(text: str) -> str:
    return re.sub(r"([\\|{}@\[\]()<>#*_~])", r"\\\1", text)


def commentary(text: str) -> str:
    """little 형식. 예약 문자를 이스케이프하고, 단어 앞의 #태그 만 해시태그로 남긴다."""
    parts = re.split(r"(?<!\S)#(\w+)", text)
    return "".join(f"{{hashtag|\\#|{escape(s)}}}" if i % 2 else escape(s) for i, s in enumerate(parts))


def validate(post: Post) -> list:
    kind, n = post.get("type"), len(render_text(post))
    is_video = kind == "video"
    return [e for e in (
        n > 3000 and f"LinkedIn: 태그와 링크를 붙인 본문 {n}자 > 3000",
        kind == "article" and not post.get("link") and "LinkedIn: article 은 link 필요",
        kind == "article" and not post.get("title", "").strip() and "LinkedIn: article 은 title 필요",
    ) if e] + [e for m in post.get("media") or () for e in (
        media.video_errors("LinkedIn", m, (".mp4",), 500 * media.MB, (3, 30 * 60), 75 * 1024) if is_video
        else media.image_errors("LinkedIn", m, ("JPEG", "PNG", "GIF"), max_pixels=MAX_PIXELS))]


def content(post: Post, urns: list) -> dict:
    title, alts = post.get("title", "").strip(), media.option(post, "alt_texts") or []
    alt = lambda i: {"altText": alts[i]} if i < len(alts) and alts[i] else {}  # noqa: E731
    build = {
        "text": lambda: {},
        "image": lambda: {"media": {"id": urns[0], **alt(0)}},
        "carousel": lambda: {"multiImage": {"images": [{"id": u, **alt(i)} for i, u in enumerate(urns)]}},
        "video": lambda: {"media": {"id": urns[0], **({"title": title} if title else {})}},
        "article": lambda: {"article": {"source": post["link"], "title": title,
                                        **({"description": media.option(post, "description")} if media.option(post, "description") else {}),
                                        **({"thumbnail": urns[0]} if urns else {})}},
    }[post["type"]]()
    return {"content": build} if build else {}


def body(post: Post, author: str, urns: list) -> dict:
    return {"author": author, "commentary": commentary(render_text(post)), "visibility": "PUBLIC",
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
            **content(post, urns), "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False}


# ---------------------------------------------------------------- 부수효과

def _call(env: Env, method: str, path: str, label: str, headers: Mapping[str, str] = {}, **kw: Any) -> rest.Response:
    token = env["MKT_LINKEDIN_TOKEN"]
    return rest.request(method, f"{API}/{path}", label=f"LinkedIn {label}", secrets=[token], headers={
        "Authorization": f"Bearer {token}", "Linkedin-Version": env.get("MKT_LINKEDIN_VERSION") or VERSION,
        "X-Restli-Protocol-Version": "2.0.0", **headers}, **kw)


def _userinfo(env: Env) -> dict:
    return _call(env, "GET", "v2/userinfo", "계정 조회", retries=2).json()


def _author(env: Env) -> str:
    urn = env.get("MKT_LINKEDIN_AUTHOR_URN") or f"urn:li:person:{_userinfo(env).get('sub', '')}"
    if not URN.match(urn):
        raise ChannelError("LinkedIn: MKT_LINKEDIN_AUTHOR_URN 형식 오류 (예: urn:li:person:abc123)")
    return urn


def _upload_image(env: Env, author: str, path: str, sleep: Callable[[float], None]) -> str:
    v = _call(env, "POST", "rest/images", "이미지 업로드 시작", query={"action": "initializeUpload"}, retries=2, sleep=sleep,
              json={"initializeUploadRequest": {"owner": author}}).json()["value"]
    token = env["MKT_LINKEDIN_TOKEN"]
    rest.request("PUT", media.trusted(v["uploadUrl"], ("linkedin.com",), "LinkedIn"), label="LinkedIn 이미지 업로드",
                 data=Path(path).read_bytes(), headers={"Authorization": f"Bearer {token}", "Content-Type": "application/octet-stream"},
                 retries=2, sleep=sleep, timeout=300, secrets=[token])
    return v["image"]


def _upload_video(env: Env, author: str, path: str, sleep: Callable[[float], None]) -> str:
    v = _call(env, "POST", "rest/videos", "영상 업로드 시작", query={"action": "initializeUpload"}, retries=2, sleep=sleep,
              json={"initializeUploadRequest": {"owner": author, "fileSizeBytes": Path(path).stat().st_size,
                                                "uploadCaptions": False, "uploadThumbnail": False}}).json()["value"]

    def part(i: int, ins: Mapping[str, Any]) -> str:
        r = rest.request("PUT", media.trusted(ins["uploadUrl"], ("linkedin.com",), "LinkedIn"), label=f"LinkedIn 영상 조각 {i + 1}",
                         data=media.read_range(path, ins["firstByte"], ins["lastByte"] - ins["firstByte"] + 1),
                         headers={"Content-Type": "application/octet-stream"}, retries=2, sleep=sleep, timeout=300)
        etag = r.headers.get("etag", "").strip('"')
        if not etag:
            raise ChannelError("LinkedIn 영상 업로드: 응답에 ETag 가 없음")
        return etag
    etags = [part(i, ins) for i, ins in enumerate(v["uploadInstructions"])]
    _call(env, "POST", "rest/videos", "영상 업로드 완료", query={"action": "finalizeUpload"},
          json={"finalizeUploadRequest": {"video": v["video"], "uploadToken": v.get("uploadToken", ""), "uploadedPartIds": etags}})

    def fetch() -> tuple:
        try:
            state = _call(env, "GET", f"rest/videos/{urllib.parse.quote(v['video'], safe='')}", "영상 상태",
                          retries=2, sleep=sleep).json().get("status")
        except ChannelError as e:
            if e.status == 403:
                return "done", 0
            raise
        return {"AVAILABLE": "done", "PROCESSING_FAILED": "failed"}.get(state, "wait"), 5
    media.wait_ready(fetch, "LinkedIn", sleep=sleep)
    return v["video"]


def publish(env: Env, post: Post, sleep: Callable[[float], None] = time.sleep) -> Published:
    author = _author(env)
    upload = _upload_video if post["type"] == "video" else _upload_image
    urns = [upload(env, author, m, sleep) for m in post.get("media") or ()]
    r = _call(env, "POST", "rest/posts", "게시", json=body(post, author, urns), final=True)
    urn = r.headers.get("x-restli-id")
    if not urn:
        raise AmbiguousPublish("LinkedIn: 성공 응답이지만 게시물 ID 가 없음", status=r.status)
    return Published(urn, f"https://www.linkedin.com/feed/update/{urn}/")


def check(env: Env) -> Mapping[str, Any]:
    d = _userinfo(env)
    return {"id": d.get("sub"), "name": d.get("name"), "author": env.get("MKT_LINKEDIN_AUTHOR_URN") or f"urn:li:person:{d.get('sub')}"}


def delete(env: Env, media_id: str) -> None:
    _call(env, "DELETE", f"rest/posts/{urllib.parse.quote(media_id, safe='')}", "삭제", headers={"X-RestLi-Method": "DELETE"})


def _introspected(env: Env) -> str | None:
    cid, secret, token = (env.get(f"MKT_LINKEDIN_{k}", "") for k in ("CLIENT_ID", "CLIENT_SECRET", "TOKEN"))
    if not (cid and secret and token):
        return None
    d = rest.request("POST", "https://www.linkedin.com/oauth/v2/introspectToken", label="LinkedIn 토큰 조회", retries=2,
                     form={"client_id": cid, "client_secret": secret, "token": token}, secrets=[secret, token]).json()
    return str(d["expires_at"]) if d.get("expires_at") else None


def token_info(env: Env) -> TokenInfo:
    t = _oauth.parse_expiry(env.get("MKT_LINKEDIN_TOKEN_EXPIRES_AT") or _introspected(env))
    note = "60일마다 `hub login linkedin` 으로 다시 로그인해야 함 (자동 갱신은 일부 파트너에게만 제공)"
    return TokenInfo(t.astimezone(timezone.utc).isoformat() if t else None, note if t else f"만료 시각을 알 수 없음. {note}")


CHANNEL = Channel(
    id="linkedin", label="LinkedIn",
    types={"text": (0, 0), "image": (1, 1), "carousel": (2, 20), "video": (1, 1), "article": (0, 1)},
    text_max=3000, default_aspect="1x1",
    env=(EnvKey("MKT_LINKEDIN_TOKEN", "`hub login linkedin` 이 저장 (60일)"),
         EnvKey("MKT_LINKEDIN_CLIENT_ID", "linkedin.com/developers > 앱 > Auth. 로그인할 때 필요", required=False, secret=False),
         EnvKey("MKT_LINKEDIN_CLIENT_SECRET", "같은 화면의 Primary Client Secret. 로그인할 때 필요", required=False),
         EnvKey("MKT_LINKEDIN_AUTHOR_URN", "로그인이 저장. 비우면 토큰의 계정을 사용", required=False, secret=False),
         EnvKey("MKT_LINKEDIN_TOKEN_EXPIRES_AT", "로그인이 저장하는 만료 시각", required=False, secret=False),
         EnvKey("MKT_LINKEDIN_VERSION", "API 버전 YYYYMM. 출시 후 최소 1년 지원", required=False, secret=False, default=VERSION)),
    setup_url="https://www.linkedin.com/developers/apps",
    setup_steps=(
        "앱에 연결할 LinkedIn 페이지를 만든다 (앱 생성에 필요. 게시는 개인 프로필로 된다).",
        "https://www.linkedin.com/developers/apps 에서 앱을 만들고 페이지를 연결한다.",
        "Products 탭에서 'Share on LinkedIn' 과 'Sign in with LinkedIn using OpenID Connect' 를 추가한다.",
        "Auth 탭의 Authorized redirect URLs 에 정확히 http://localhost:8765/callback 을 등록한다.",
        "MKT_LINKEDIN_CLIENT_ID, MKT_LINKEDIN_CLIENT_SECRET 을 .env 에 넣는다.",
        "`hub login linkedin` 을 실행해 허용한 뒤 `hub check linkedin` 으로 계정을 확인한다.",
        "토큰은 60일 뒤 만료되고 자동 갱신이 없다. 만료 전에 `hub login linkedin` 을 다시 실행한다.",
        "참고: API 버전 202611 은 최소 2027-11 까지 지원된다. 이후 버전 오류가 나면 MKT_LINKEDIN_VERSION 을 올린다.",
    ),
    validate=validate, publish=publish, check=check, token_info=token_info, delete=delete)
