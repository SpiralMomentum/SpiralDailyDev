"""Facebook 페이지 채널. 파일을 직접 올리므로 공개 URL 호스팅이 필요 없다.

확인 문서 (2027-01-01):
- 텍스트/링크, 삭제, 권한: https://developers.facebook.com/docs/pages-api/posts
- 사진(4MB, caption, published=false 후 attached_media): https://developers.facebook.com/docs/graph-api/reference/page/photos/
- Reels(3~90초, 9:16, 최소 540x960, 24시간 30건, status 필드): https://developers.facebook.com/docs/video-api/guides/reels-publishing
- 일반 영상(source, description): https://developers.facebook.com/docs/graph-api/reference/page/videos/ ,
  호스트 graph-video: https://developers.facebook.com/docs/video-api/guides/publishing
- 게시물 지표: https://developers.facebook.com/docs/graph-api/reference/insights/
- 영상 지표: https://developers.facebook.com/docs/graph-api/reference/video/video_insights/
- permalink_url: https://developers.facebook.com/docs/graph-api/reference/page-post/
미확인 (문서에 수치나 설명 없음):
- 본문 최대 글자 수. 널리 쓰이는 63,206 을 상한으로 둔다
- 다중 사진 최대 장수. 10장으로 제한한다
- 일반 영상의 최대 용량. 1GB 로 제한한다
- 영상 객체의 permalink_url 과 DELETE, 행동별 지표의 키 이름(like, comment, share)
- 사진/글의 AI 표시 필드. Reels 에만 is_ai_generated 를 보낸다
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Mapping, Optional

from channels import _meta
from common.hosting import is_url
from hub import rest
from hub.contract import AmbiguousPublish, Channel, ChannelError, Env, EnvKey, Post, Published, TokenInfo

LABEL = "Facebook"
GRAPH, GRAPH_VIDEO, RUPLOAD = "https://graph.facebook.com", "https://graph-video.facebook.com", "https://rupload.facebook.com"
VERSION = "v27.0"
IMAGE_EXT, VIDEO_EXT = frozenset({".jpg", ".jpeg", ".png"}), frozenset({".mp4", ".mov"})
EXPECTED_EXT = {"image": IMAGE_EXT, "carousel": IMAGE_EXT, "video": VIDEO_EXT, "text": frozenset()}
IMAGE_MAX_BYTES, VIDEO_MAX_BYTES, TEXT_MAX = 4 * 1024 * 1024, 1024 ** 3, 63206
REEL_SECONDS, REEL_MIN = (3, 90), (540, 960)
STATUS_TRIES, STATUS_INTERVAL = 36, 5.0  # Reels 처리 확인 최대 3분


# ---------------------------------------------------------------- 순수 함수

def render_text(post: Post) -> str:
    """text 의 링크는 미리보기(link 필드)로 가고, 사진과 영상은 본문에 붙는다."""
    text = post.get("text", "")
    return _meta.paragraphs(text, "" if post["type"] == "text" else post.get("link") or "", _meta.hashtags(text, post.get("tags")))


def reel_problem(meta: Mapping[str, Any]) -> str:
    """Reels 규격에 맞지 않는 이유. 맞으면 빈 문자열."""
    w, h = meta["size"]
    return ("" if REEL_SECONDS[0] <= meta["duration"] <= REEL_SECONDS[1] and abs(w / h - 9 / 16) < 0.01
            and w >= REEL_MIN[0] and h >= REEL_MIN[1]
            else f"{w}x{h} {meta['duration']:.1f}초 (Reels 는 9:16, 540x960 이상, 3~90초)")


def attached_media(photo_ids: list) -> dict:
    return {f"attached_media[{i}]": json.dumps({"media_fbid": pid}) for i, pid in enumerate(photo_ids)}


def status_result(status: Mapping[str, Any]) -> tuple:
    """Video status -> (끝났는가, 오류 메시지)."""
    phases = [status.get(k) or {} for k in ("uploading_phase", "processing_phase", "publishing_phase")]
    errors = [p.get("error") or p.get("errors") for p in phases]
    if status.get("video_status") in ("error", "expired") or any(errors) or any(p.get("status") == "error" for p in phases):
        first = next((e for e in errors if e), None)
        return True, str((first.get("message") if isinstance(first, dict) else first) or status.get("video_status"))
    return phases[2].get("status") in ("complete", "completed"), ""


# ---------------------------------------------------------------- 파일 읽기

def image_errors(m: str) -> list:
    p = Path(m)
    if is_url(m) or not p.is_file():
        return []
    from PIL import Image
    try:
        with Image.open(p) as im:
            fmt = im.format
    except OSError:
        return [f"{p.name}: 이미지를 읽을 수 없음"]
    return [e for e in (p.stat().st_size > IMAGE_MAX_BYTES and f"{p.name}: {p.stat().st_size} bytes > 4MB",
                        fmt not in ("JPEG", "PNG") and f"{p.name}: 포맷 {fmt} (JPEG/PNG만 허용)") if e]


def video_format(post: Post) -> str:
    """reel | video. options.format 이 없으면 Reels 규격에 맞는 로컬 파일만 reel."""
    chosen = (post.get("options") or {}).get("format")
    if chosen:
        return chosen
    m = post["media"][0]
    return "video" if is_url(m) or reel_problem(_meta.video_meta(m)) else "reel"


def check_video(post: Post) -> list:
    chosen, m = (post.get("options") or {}).get("format"), post["media"][0]
    if chosen not in (None, "reel", "video"):
        return [f"options.format 은 reel 또는 video (현재 {chosen})"]
    if is_url(m) or not Path(m).is_file():
        return []
    errs = _meta.video_errors(m, max_bytes=VIDEO_MAX_BYTES, seconds=(0.1, float("inf")))
    bad = reel_problem(_meta.video_meta(m)) if chosen == "reel" and not errs else ""
    return errs or ([bad] if bad else [])


def validate(post: Post) -> list:
    media, text = list(post.get("media") or []), render_text(post)
    wrong = [f"지원하지 않는 미디어: {Path(m.split('?')[0]).name}" for m in media
             if Path(m.split("?")[0]).suffix.lower() not in EXPECTED_EXT.get(post["type"], frozenset())]
    return [*wrong, *([f"{LABEL}: 본문 {len(text)}자 > {TEXT_MAX}"] if len(text) > TEXT_MAX else []),
            *(e for m in media if post["type"] in ("image", "carousel") for e in image_errors(m)),
            *(check_video(post) if post["type"] == "video" and media and not wrong else [])]


# ---------------------------------------------------------------- API 호출

def base(env: Env, host: str = GRAPH) -> str:
    return f"{host}/{env.get('MKT_FB_GRAPH_VERSION') or VERSION}"


def page_url(env: Env, edge: str, host: str = GRAPH) -> str:
    return f"{base(env, host)}/{env['MKT_FB_PAGE_ID']}/{edge}"


def get(env: Env, path: str, label: str, retries: int = 2, **query: Any) -> dict:
    token = env["MKT_FB_PAGE_TOKEN"]
    return rest.request("GET", f"{base(env)}/{path}", label=f"{LABEL} {label}", query={**query, "access_token": token},
                        retries=retries, secrets=[token]).json()


def media_part(field: str, url_field: str, media: str) -> tuple:
    """(폼 필드, 파일 목록)"""
    return ({url_field: media}, ()) if is_url(media) else ({}, (rest.file_part(field, media),))


def permalink(env: Env, object_id: str) -> Optional[str]:
    link = _meta.best_effort("permalink 조회", lambda: get(env, object_id, "permalink", fields="permalink_url").get("permalink_url"))
    return f"https://www.facebook.com{link}" if link and link.startswith("/") else link


def post_text(env: Env, post: Post) -> Published:
    body = _meta.final_post(f"{LABEL} 글 게시", page_url(env, "feed"), env["MKT_FB_PAGE_TOKEN"],
                            {"message": render_text(post), "link": post.get("link") or None})
    pid = _meta.published_id(f"{LABEL} 글 게시", body, "id")
    return Published(pid, permalink(env, pid))


def post_image(env: Env, post: Post) -> Published:
    fields, files = media_part("source", "url", post["media"][0])
    body = _meta.final_post(f"{LABEL} 사진 게시", page_url(env, "photos"), env["MKT_FB_PAGE_TOKEN"],
                            {"caption": render_text(post) or None, **fields}, files=files, timeout=180)
    pid = _meta.published_id(f"{LABEL} 사진 게시", body, "post_id", "id")
    return Published(pid, permalink(env, pid), {"photo_id": body.get("id")})


def upload_photo(env: Env, media: str) -> str:
    """게시하지 않은 사진으로 올린다. 게시하지 않으면 Facebook 이 약 24시간 뒤 지운다."""
    token = env["MKT_FB_PAGE_TOKEN"]
    fields, files = media_part("source", "url", media)
    return str(rest.request("POST", page_url(env, "photos"), label=f"{LABEL} 사진 업로드",
                            form={"published": "false", **fields, "access_token": token}, files=files, timeout=180,
                            retries=2, secrets=[token]).json()["id"])


def post_carousel(env: Env, post: Post) -> Published:
    with _meta.as_channel_error(f"{LABEL} 사진 업로드", (env["MKT_FB_PAGE_TOKEN"],)):
        ids = [upload_photo(env, m) for m in post["media"]]
    body = _meta.final_post(f"{LABEL} 다중 사진 게시", page_url(env, "feed"), env["MKT_FB_PAGE_TOKEN"],
                            {"message": render_text(post) or None, **attached_media(ids)})
    pid = _meta.published_id(f"{LABEL} 다중 사진 게시", body, "id")
    return Published(pid, permalink(env, pid), {"photo_ids": ids})


def wait_published(env: Env, video_id: str) -> dict:
    """처리 결과 확인. 명시적 오류만 실패로 보고, 시간 초과나 조회 실패는 처리 중으로 남긴다."""
    for n in range(STATUS_TRIES):
        status = _meta.best_effort("영상 상태 조회", lambda: get(env, video_id, "영상 상태", retries=0, fields="status").get("status"))
        if not isinstance(status, dict):
            break
        done, error = status_result(status)
        if error:
            raise ChannelError(f"{LABEL} 영상 처리 실패 (video {video_id}): {error}")
        if done:
            return {}
        if n < STATUS_TRIES - 1:
            time.sleep(STATUS_INTERVAL)
    return {"processing": True}


def upload_reel(env: Env, media: str) -> str:
    token = env["MKT_FB_PAGE_TOKEN"]
    vid = str(rest.request("POST", page_url(env, "video_reels"), label=f"{LABEL} Reels 시작",
                           json={"upload_phase": "start", "access_token": token}, retries=2, secrets=[token]).json()["video_id"])
    data = b"" if is_url(media) else Path(media).read_bytes()
    where = {"file_url": media} if is_url(media) else {"offset": "0", "file_size": str(len(data))}
    done = rest.request("POST", f"{base(env, RUPLOAD).replace(RUPLOAD, RUPLOAD + '/video-upload')}/{vid}",
                        label=f"{LABEL} Reels 업로드", data=data, timeout=600, secrets=[token],
                        headers={"Authorization": f"OAuth {token}", "Content-Type": "application/octet-stream", **where}).json()
    if not done.get("success"):
        raise ChannelError(f"{LABEL} Reels 업로드 실패 (video {vid})")
    return vid


def post_reel(env: Env, post: Post) -> Published:
    token = env["MKT_FB_PAGE_TOKEN"]
    with _meta.as_channel_error(f"{LABEL} Reels 업로드", (token,)):
        vid = upload_reel(env, post["media"][0])
    body = _meta.final_post(f"{LABEL} Reels 게시", page_url(env, "video_reels"), token, {
        "video_id": vid, "upload_phase": "finish", "video_state": "PUBLISHED", "description": render_text(post) or None,
        "title": post.get("title") or None, "is_ai_generated": "true" if post.get("ai_generated") else None})
    if body.get("success") is not True:
        raise (ChannelError if body.get("success") is False else AmbiguousPublish)(f"{LABEL} Reels 게시 확인 실패 (video {vid})")
    return Published(vid, extra={"format": "reel", **wait_published(env, vid)}, permalink=permalink(env, vid))


def post_video(env: Env, post: Post) -> Published:
    fields, files = media_part("source", "file_url", post["media"][0])
    body = _meta.final_post(f"{LABEL} 영상 게시", page_url(env, "videos", GRAPH_VIDEO), env["MKT_FB_PAGE_TOKEN"],
                            {"description": render_text(post) or None, "title": post.get("title") or None, **fields},
                            files=files, timeout=900)
    vid = _meta.published_id(f"{LABEL} 영상 게시", body, "id", "video_id")
    return Published(vid, extra={"format": "video", **wait_published(env, vid)}, permalink=permalink(env, vid))


def publish(env: Env, post: Post) -> Published:
    kind = post["type"]
    if kind == "video":
        with _meta.as_channel_error(f"{LABEL} 영상 확인", ()):
            kind = video_format(post)
    return {"text": post_text, "image": post_image, "carousel": post_carousel, "reel": post_reel, "video": post_video}[kind](env, post)


def check(env: Env) -> Mapping[str, Any]:
    return get(env, env["MKT_FB_PAGE_ID"], "페이지 조회", fields="id,name,link")


def token_info(env: Env) -> TokenInfo:
    data = _meta.app_debug_token(env, base(env), env["MKT_FB_PAGE_TOKEN"], LABEL)
    if data is None:
        return TokenInfo(None, "장기 페이지 토큰은 만료일이 없음(비밀번호 변경 등으로 무효화 가능). "
                               "확인하려면 MKT_META_APP_ID, MKT_META_APP_SECRET 필요")
    return _meta.token_info_from(data, False)


def delete(env: Env, media_id: str) -> None:
    token = env["MKT_FB_PAGE_TOKEN"]
    done = rest.request("DELETE", f"{base(env)}/{media_id}", label=f"{LABEL} 삭제", query={"access_token": token}, secrets=[token]).json()
    if not (done is True or isinstance(done, dict) and done.get("success")):
        raise ChannelError(f"{LABEL}: 삭제 확인 응답이 없음. 페이지에서 확인 필요")


def total(value: Any) -> float:
    return float(sum(value.values()) if isinstance(value, dict) else value)


def by_action(value: Any) -> dict:
    """{"COMMENT": 1, "share": 2} -> {"comments": 1.0, "shares": 2.0}"""
    low = {k.lower(): v for k, v in value.items()} if isinstance(value, dict) else {}
    return {out: float(low[k]) for k, out in (("comment", "comments"), ("share", "shares")) if k in low}


def read_insights(env: Env, path: str, *names: str) -> dict:
    return _meta.insight_values(get(env, path, "지표 조회 (read_insights, pages_read_engagement 권한 필요)", metric=",".join(names)))


def metrics(env: Env, media_id: str) -> Mapping[str, float]:
    """게시물 ID 는 '페이지_게시물' 형식, 밑줄이 없으면 영상 ID."""
    if "_" in media_id:
        got = read_insights(env, f"{media_id}/insights", "post_media_view", "post_clicks", "post_reactions_like_total",
                            "post_activity_by_action_type")
        names = {"post_media_view": "views", "post_clicks": "clicks", "post_reactions_like_total": "likes"}
        return {**{out: total(got[k]) for k, out in names.items() if k in got}, **by_action(got.get("post_activity_by_action_type"))}
    try:
        got = read_insights(env, f"{media_id}/video_insights", "fb_reels_total_plays", "post_video_likes_by_reaction_type",
                            "post_video_social_actions")
    except ChannelError as e:
        if e.status != 400:
            raise
        got = {}
    if not got:  # Reels 가 아닌 영상은 Reels 지표가 비어 있거나 거절된다
        got = read_insights(env, f"{media_id}/video_insights", "total_video_views")
    names = {"fb_reels_total_plays": "views", "total_video_views": "views", "post_video_likes_by_reaction_type": "likes"}
    return {**{out: total(got[k]) for k, out in names.items() if k in got}, **by_action(got.get("post_video_social_actions"))}


CHANNEL = Channel(
    id="facebook", label=LABEL,
    types={"text": (0, 0), "image": (1, 1), "carousel": (2, 10), "video": (1, 1)}, text_max=TEXT_MAX,
    env=(
        EnvKey("MKT_FB_PAGE_ID", "me/accounts 조회 결과의 페이지 id (페이지 > 정보 > 페이지 투명성에서도 확인)", secret=False),
        EnvKey("MKT_FB_PAGE_TOKEN", "장기 사용자 토큰으로 me/accounts 를 조회한 결과의 access_token"),
        EnvKey("MKT_FB_GRAPH_VERSION", "바꿀 필요 없음", required=False, secret=False, default=VERSION),
        *_meta.APP_ENV,
    ),
    setup_url="https://developers.facebook.com/tools/explorer/",
    setup_steps=(
        "facebook.com/pages/create 에서 브랜드 페이지를 만든다 (본인이 관리자).",
        "Instagram 용 Meta 앱에 페이지 관리 이용 사례를 추가한다.",
        "그래프 API 탐색기에서 앱을 고르고 pages_show_list, pages_manage_posts, pages_read_engagement, read_insights 권한으로 사용자 토큰을 만든다.",
        "GET oauth/access_token?grant_type=fb_exchange_token&client_id=<앱ID>&client_secret=<시크릿>&fb_exchange_token=<사용자 토큰> 으로 60일 사용자 토큰을 받는다.",
        "60일 토큰으로 GET me/accounts 를 호출해 페이지의 id 와 access_token 을 MKT_FB_PAGE_ID, MKT_FB_PAGE_TOKEN 에 넣는다 (이 페이지 토큰은 만료일이 없다).",
        "(선택) MKT_META_APP_ID, MKT_META_APP_SECRET 을 넣으면 토큰 상태를 확인한다.",
    ),
    default_aspect="4x5", validate=validate, publish=publish, check=check, token_info=token_info, delete=delete, metrics=metrics,
)
