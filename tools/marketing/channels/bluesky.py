"""Bluesky 게시 (AT Protocol).

확인한 문서 (2027-01-01. docs.bsky.app 은 bsky.network/docs 로 옮겨졌다):
- https://bsky.network/docs/about-bluesky-content/posts : 글 레코드, 이미지 2,000,000바이트, 비율 정보
- https://bsky.network/docs/about-bluesky-content/post-richtext : facets 는 UTF-8 바이트 오프셋, 끝은 제외, 겹침 불가
- https://bsky.network/docs/about-bluesky-content/video : 서비스 토큰 -> video.bsky.app 업로드 -> 작업 조회 -> blob 사용, 이메일 인증 필요
- https://bsky.network/docs/rate-limits : createSession 30회/5분, 300회/일
- https://github.com/bluesky-social/atproto 의 lexicon : app.bsky.feed.post(300 grapheme, 3000바이트, key=tid),
  embed.images(4장, 2MB), embed.video(mp4, 300MB), com.atproto.repo.putRecord(있으면 덮어씀), deleteRecord, feed.getPosts
- https://atproto.com/specs/tid : 레코드 키 형식
멱등성: 홍보물 id 와 생성 시각에서 항상 같은 TID 를 만들어 putRecord 한다. 다시 보내도 같은 레코드라 글이 2개가 되지 않는다.
grapheme 수는 표준 라이브러리로 근사한다 (graphemes 참고).
미확인: 영상 길이·하루 개수 제한 수치, 웹 주소 형식(bsky.app/profile/../post/..),
삭제한 글과 같은 키로 다시 게시했을 때 앱 표시. @핸들은 멘션으로 바꾸지 않는다 (알림이 가지 않는 일반 글자).
"""
from __future__ import annotations

import hashlib
import re
import time
import unicodedata
from datetime import datetime, timezone
from typing import Any, Mapping, Optional
from urllib.parse import quote, urlsplit

from channels import _simple as s
from hub import rest
from hub.contract import Channel, ChannelError, Env, EnvKey, Post, Published, TokenInfo

HOST, VIDEO_HOST, PUBLIC_API = "https://bsky.social", "https://video.bsky.app", "https://public.api.bsky.app"
COLLECTION = "app.bsky.feed.post"
TEXT_MAX, BYTES_MAX, LINK_SHOWN = 300, 3000, 40
RULES = {"image": s.Rule(("image/jpeg", "image/png", "image/webp"), 2_000_000), "video": s.Rule(("video/mp4",), 300_000_000)}
POLL_SECONDS, POLL_MAX = 3, 300
B32 = "234567abcdefghijklmnopqrstuvwxyz"


# ---------------------------------------------------------------- 본문과 facets (순수 함수)

def shown_link(link: str) -> str:
    """화면용 축약 주소(스킴과 쿼리 제외). 전체 주소는 facet 이 가진다."""
    u = urlsplit(link)
    text = (u.netloc + u.path).rstrip("/")
    return text if len(text) <= LINK_SHOWN else text[:LINK_SHOWN - 1] + "…"


def _parts(post: Post) -> tuple:
    text, link, tags = s.sections(post)
    return text, shown_link(link) if link else "", tags, link


def render_text(post: Post) -> str:
    """링크는 축약해 보여준다. 누르면 post["link"] 전체 주소로 간다."""
    return "\n\n".join(p for p in _parts(post)[:3] if p)


def _facet(text: str, start: int, end: int, feature: Mapping[str, str]) -> dict:
    """문자 위치를 UTF-8 바이트 위치로 바꾼다."""
    at = len(text[:start].encode())
    return {"index": {"byteStart": at, "byteEnd": at + len(text[start:end].encode())}, "features": [dict(feature)]}


def _link(uri: str) -> dict:
    return {"$type": "app.bsky.richtext.facet#link", "uri": quote(uri, safe="%/:?#[]@!$&'()*+,;=~-._")}


def _tag_spans(text: str) -> list:
    """공식 예제 규칙: 공백 뒤 #, 숫자로 시작하지 않음, 끝 문장 부호 제외."""
    def end(m: re.Match) -> int:
        e = m.end()
        while e > m.start() and unicodedata.category(text[e - 1]).startswith("P"):
            e -= 1
        return e
    spans = ((m.start(), end(m)) for m in re.finditer(r"(?<!\S)#[^\d\s]\S*", text))
    return [(a, b) for a, b in spans if 1 < b - a <= 65]


def facets(post: Post) -> list:
    text, shown, _, link = _parts(post)
    body = render_text(post)
    at = len(text) + 2 if text else 0
    found = ([_facet(body, at, at + len(shown), _link(link))] if link else []) \
        + [_facet(body, a, b, _link(body[a:b])) for a, b in s.url_spans(body)] \
        + [_facet(body, a, b, {"$type": "app.bsky.richtext.facet#tag", "tag": body[a + 1:b]}) for a, b in _tag_spans(body)]
    return sorted(found, key=lambda f: f["index"]["byteStart"])


def graphemes(text: str) -> int:
    """사용자가 보는 글자 수의 근사값 (UAX #29 전체 구현이 아님).

    새 글자로 세지 않는 것: 결합 문자, 변형 선택자, ZWJ 와 그 다음 문자, 피부색, 태그 문자,
    국기의 두 번째 지역 문자, 한글 중성·종성 자모, CRLF 의 LF. 그 외 코드 포인트는 1로 센다.
    """
    count, prev, flags = 0, "", 0
    for c in text:
        o = ord(c)
        flag = 0x1F1E6 <= o <= 0x1F1FF
        joins = bool(prev) and (unicodedata.category(c) in ("Mn", "Me", "Mc") or c == "\u200d" or prev == "\u200d"
                                or 0x1F3FB <= o <= 0x1F3FF or 0xE0020 <= o <= 0xE007F
                                or 0x1160 <= o <= 0x11FF or (prev == "\r" and c == "\n") or (flag and flags % 2 == 1))
        flags = flags + 1 if flag else 0
        count, prev = count + (not joins), c
    return count


def validate(post: Post) -> list:
    body = render_text(post)
    n, size = graphemes(body), len(body.encode())
    return [e for e in (n > TEXT_MAX and f"Bluesky: 링크·태그 포함 {n}자 > {TEXT_MAX}",
                        size > BYTES_MAX and f"Bluesky: 본문 {size}바이트 > {BYTES_MAX}",
                        post.get("link") and not s.is_url(post["link"]) and "Bluesky: link 는 https:// 로 시작해야 함") if e] \
        + s.media_errors(post, "Bluesky", s.rules_for(post, RULES)) + s.alt_errors(post, "Bluesky")


def record_key(post: Post) -> str:
    """홍보물마다 고정된 TID: 생성 시각(초) + id 해시로 채운 마이크로초와 clock id."""
    created = datetime.fromisoformat(post.get("created_at") or "2027-01-01T00:00:00+00:00")
    h = int.from_bytes(hashlib.sha256(post["id"].encode()).digest()[:8])
    n = (int(created.timestamp()) * 1_000_000 + h % 1_000_000) << 10 | (h >> 32) % 1024
    return "".join(B32[n >> shift & 31] for shift in range(60, -1, -5))


def record(post: Post, embed: Optional[Mapping[str, Any]], now: datetime) -> dict:
    lang, marks = s.language(post), facets(post)
    return {"$type": COLLECTION, "text": render_text(post),
            "createdAt": now.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            **({"facets": marks} if marks else {}), **({"langs": [lang]} if lang else {}), **({"embed": embed} if embed else {})}


def _ratio(blob: s.Blob) -> dict:
    size = s.blob_size(blob)
    return {"aspectRatio": {"width": size[0], "height": size[1]}} if size else {}


# ---------------------------------------------------------------- 호출

def _xrpc(host: str, method: str, nsid: str, *, token: str = "", headers: Mapping[str, str] = {}, secrets: tuple = (),
          need: tuple = (), final: bool = False, **kw: Any) -> Any:
    label = f"Bluesky {nsid.rsplit('.', 1)[1]}"
    auth = {"Authorization": f"Bearer {token}"} if token else {}
    r = rest.request(method, f"{host}/xrpc/{nsid}", label=label, headers={**auth, **headers}, secrets=[token, *secrets],
                     final=final, **kw)
    return s.parsed(r, label, need=need, final=final)


def _pds(session: Mapping[str, Any], fallback: str) -> str:
    """계정이 실제로 있는 서버. 로그인 응답의 DID 문서에서 찾는다."""
    services = (session.get("didDoc") or {}).get("service") or []
    url = next((str(x.get("serviceEndpoint", "")) for x in services if str(x.get("id", "")).endswith("#atproto_pds")), "")
    return url.rstrip("/") if url.startswith("https://") else fallback


def _login(env: Env) -> dict:
    handle = s.setting(env, "MKT_BSKY_HANDLE", r"@?[A-Za-z0-9.:-]+", "이름.bsky.social 형태여야 함").lstrip("@")
    password = s.setting(env, "MKT_BSKY_APP_PASSWORD")
    host = s.setting({"MKT_BSKY_HOST": env.get("MKT_BSKY_HOST") or HOST}, "MKT_BSKY_HOST",
                     r"https://[A-Za-z0-9.-]+(?::\d+)?/?", "https://bsky.social 형태여야 함").rstrip("/")
    d = _xrpc(host, "POST", "com.atproto.server.createSession", json={"identifier": handle, "password": password},
              secrets=(password,), need=("accessJwt", "did"))
    return {"token": d["accessJwt"], "did": d["did"], "handle": d.get("handle") or handle, "pds": _pds(d, host),
            "email_confirmed": d.get("emailConfirmed")}


def _images(ses: Mapping[str, Any], post: Post, blobs: list) -> dict:
    def upload(b: s.Blob) -> Any:
        return _xrpc(ses["pds"], "POST", "com.atproto.repo.uploadBlob", token=ses["token"], data=b.data,
                     headers={"Content-Type": b.mime}, timeout=300, retries=2, need=("blob",))["blob"]
    return {"$type": "app.bsky.embed.images",
            "images": [{"alt": a, "image": upload(b), **_ratio(b)} for b, a in zip(blobs, s.alts(post))]}


def _video(ses: Mapping[str, Any], post: Post, blobs: list) -> dict:
    """영상 서비스가 먼저 변환하게 해 게시 직후 빈 영상이 보이지 않게 한다 (공식 권장 절차)."""
    if ses["email_confirmed"] is False:
        raise ChannelError("Bluesky: 영상 게시에는 계정 이메일 인증이 필요함")
    blob, alt = blobs[0], s.alts(post)[0]
    service = _xrpc(ses["pds"], "GET", "com.atproto.server.getServiceAuth", token=ses["token"], retries=2, need=("token",),
                    query={"aud": f"did:web:{urlsplit(ses['pds']).netloc}", "lxm": "com.atproto.repo.uploadBlob",
                           "exp": int(time.time()) + 1800})["token"]
    # 같은 영상이 이미 처리됐으면 오류 상태(409)로 기존 작업 정보가 온다. 본문으로 판단한다
    d = _xrpc(VIDEO_HOST, "POST", "app.bsky.video.uploadVideo", token=service, query={"did": ses["did"], "name": blob.name},
              headers={"Content-Type": blob.mime}, data=blob.data, timeout=600, ok=(*range(200, 300), 409))
    return {"$type": "app.bsky.embed.video", "video": _processed(d.get("jobStatus") or d), **({"alt": alt} if alt else {}),
            **_ratio(blob)}


def _processed(job: Mapping[str, Any]) -> Any:
    """작업이 끝날 때까지 조회해 blob 을 돌려준다."""
    job_id = job.get("jobId")
    for _ in range(POLL_MAX):
        if job.get("blob"):
            return job["blob"]
        if job.get("state") == "JOB_STATE_FAILED" or not job_id:
            raise ChannelError(f"Bluesky 영상 처리 실패: {job.get('failureCode') or ''} "
                               f"{job.get('error') or job.get('message') or ''}".strip())
        time.sleep(POLL_SECONDS)
        job = _xrpc(VIDEO_HOST, "GET", "app.bsky.video.getJobStatus", query={"jobId": job_id}, retries=2,
                    need=("jobStatus",))["jobStatus"]
    raise ChannelError(f"Bluesky 영상 처리가 {POLL_SECONDS * POLL_MAX}초 안에 끝나지 않음", transient=True)


EMBEDS = {"text": lambda ses, post, blobs: None, "image": _images, "carousel": _images, "video": _video}


def publish(env: Env, post: Post) -> Published:
    blobs = [s.load(m, i, "Bluesky", s.rules_for(post, RULES)) for i, m in enumerate(post.get("media") or [])]
    ses, rkey = _login(env), record_key(post)
    embed = EMBEDS[post["type"]](ses, post, blobs)
    d = _xrpc(ses["pds"], "POST", "com.atproto.repo.putRecord", token=ses["token"], final=True, need=("uri",),
              json={"repo": ses["did"], "collection": COLLECTION, "rkey": rkey, "record": record(post, embed, datetime.now(timezone.utc))})
    return Published(d["uri"], f"https://bsky.app/profile/{ses['handle']}/post/{rkey}", {"cid": d.get("cid")})


def check(env: Env) -> Mapping[str, Any]:
    ses = _login(env)
    return {k: ses[k] for k in ("handle", "did", "pds", "email_confirmed")}


def delete(env: Env, media_id: str) -> None:
    m = re.fullmatch(rf"at://(did:[\w:.%-]+)/{re.escape(COLLECTION)}/([\w.:~-]+)", media_id)
    if not m:
        raise ChannelError("Bluesky 삭제: 잘못된 글 주소 (at://did/app.bsky.feed.post/키 형태여야 함)")
    ses = _login(env)
    if ses["did"] != m[1]:
        raise ChannelError("Bluesky 삭제: 현재 계정의 글이 아님")
    _xrpc(ses["pds"], "POST", "com.atproto.repo.deleteRecord", token=ses["token"],
          json={"repo": m[1], "collection": COLLECTION, "rkey": m[2]})


def metrics(env: Env, media_id: str) -> Mapping[str, float]:
    """로그인 횟수 제한을 쓰지 않도록 공개 API 로 조회한다."""
    posts = _xrpc(PUBLIC_API, "GET", "app.bsky.feed.getPosts", query={"uris": media_id}, retries=2).get("posts")
    if not posts:
        raise ChannelError("Bluesky 지표: 글을 찾을 수 없음", status=404)
    p = posts[0]
    return {"likes": p.get("likeCount", 0), "comments": p.get("replyCount", 0),
            "shares": p.get("repostCount", 0) + p.get("quoteCount", 0)}


CHANNEL = Channel(
    own_length=True,
    id="bluesky", label="Bluesky",
    types={"text": (0, 0), "image": (1, 1), "carousel": (2, 4), "video": (1, 1)}, text_max=TEXT_MAX,
    env=(EnvKey("MKT_BSKY_HANDLE", "계정 핸들 (예: 이름.bsky.social)", secret=False),
         EnvKey("MKT_BSKY_APP_PASSWORD", "Bluesky 설정 > 앱 비밀번호에서 생성 (로그인 비밀번호가 아님)"),
         EnvKey("MKT_BSKY_HOST", "자체 서버(PDS)를 쓸 때만 변경", required=False, secret=False, default=HOST)),
    setup_url="https://bsky.app/settings/app-passwords",
    setup_steps=("bsky.app 에서 가입하고 이메일을 인증한다 (영상 게시에 필요)",
                 "핸들을 @ 없이 MKT_BSKY_HANDLE 에 넣는다",
                 "설정 > 개인정보 및 보안 > 앱 비밀번호에서 새 비밀번호를 만들어 MKT_BSKY_APP_PASSWORD 에 넣는다",
                 "python -m hub check bluesky 로 계정을 확인한다 (email_confirmed 가 false 면 영상 게시 불가)"),
    validate=validate, publish=publish, check=check, delete=delete, metrics=metrics,
    token_info=lambda env: TokenInfo(None, "앱 비밀번호의 만료는 문서에서 확인하지 못함. 설정에서 취소하면 무효"),
)
