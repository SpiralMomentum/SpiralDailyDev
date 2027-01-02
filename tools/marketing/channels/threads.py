"""Threads 채널. 이미 실제 게시로 검증된 최상위 threads 패키지를 감싼다 (절대 import 이므로 이 파일과 섞이지 않는다).

확인 문서 (2027-01-01):
- 글자 수(이모지는 UTF-8 바이트), 영상 제한, 링크 5개, topic_tag, is_made_with_ai: https://developers.facebook.com/docs/threads/posts
- 토큰 연장: https://developers.facebook.com/docs/threads/get-started/long-lived-tokens
- 토큰 조회: https://developers.facebook.com/docs/threads/reference/debug
- 지표: https://developers.facebook.com/docs/threads/insights
- 삭제(threads_delete): https://developers.facebook.com/docs/threads/posts/delete-posts
미확인: 같은 creation_id 로 threads_publish 를 두 번 부를 때의 동작. 문서에 없으므로 재시도하지 않는다.

태그는 첫 번째 1개만 주제 태그로 쓴다 (플랫폼 제한). link 는 text 는 미리보기(link_attachment), 나머지는 본문 끝에 붙인다.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Mapping

from channels import _meta
from common.http_api import call
from hub.contract import AmbiguousPublish, Channel, ChannelError, Env, EnvKey, Post, Published, TokenInfo
from threads import publisher as pub
from threads.config import DEFAULTS, Config, config_from

LABEL = "Threads"
VIDEO_MAX_BYTES, VIDEO_SECONDS = 1024 ** 3, (0.01, 300)
METRICS = ("views", "likes", "replies", "reposts", "quotes", "shares")


def render_text(post: Post) -> str:
    return _meta.paragraphs(post.get("text", ""), "" if post["type"] == "text" else post.get("link") or "")


def topic_of(post: Post) -> str:
    return next((str(t).lstrip("#").strip() for t in post.get("tags") or ()), "")


def char_count(text: str) -> int:
    """이모지는 UTF-8 바이트 수, 나머지는 1자. 기호(So)도 이모지로 세어 실제보다 작게 세지 않는다."""
    def is_emoji(c: str) -> bool:
        return ord(c) >= 0x1F000 and ord(c) < 0x20000 or c in "\u200d\ufe0f\u20e3" or unicodedata.category(c) == "So"
    return sum(len(c.encode()) if is_emoji(c) else 1 for c in text)


def to_job(post: Post) -> dict:
    link = post.get("link") if post["type"] == "text" else None
    return {"type": post["type"], "text": render_text(post), "media": list(post.get("media") or []),
            "link": link or None, "topic": topic_of(post) or None}


def validate(post: Post) -> list:
    job, topic = to_job(post), topic_of(post)
    size = char_count(job["text"])
    links = {*re.findall(r"https?://\S+", job["text"]), *([job["link"]] if job["link"] else [])}
    return [*pub.validate_job(job), *(e for e in (
        size > pub.TEXT_MAX and len(job["text"]) <= pub.TEXT_MAX and f"본문 {size}자 > {pub.TEXT_MAX} (이모지는 UTF-8 바이트로 계산)",
        len(links) > pub.LINK_MAX and f"링크 {len(links)}개 > {pub.LINK_MAX}",
        (len(topic) > 50 or re.search(r"[.&]", topic)) and f"주제 태그 '{topic}': 50자 이하, 마침표와 & 사용 불가",
    ) if e), *(e for m in job["media"] if pub.media_kind(m) == "video"
               for e in _meta.video_errors(m, max_bytes=VIDEO_MAX_BYTES, seconds=VIDEO_SECONDS))]


def config(env: Env) -> Config:
    return config_from({**DEFAULTS, **{k: v for k, v in env.items() if v}})


def require_quota(cfg: Config) -> None:
    used, total = pub.quota_left(pub.publishing_limit(cfg))
    if used >= total:
        raise ChannelError(f"{LABEL}: 24시간 게시 한도 초과 ({used}/{total})", transient=True)


def publish(env: Env, post: Post) -> Published:
    cfg, job = config(env), to_job(post)
    with _meta.hosted(env, cfg.host_provider) as upload:
        with _meta.as_channel_error(f"{LABEL} 게시 준비", (cfg.token,)):
            require_quota(cfg)
            params = pub.root_params(cfg, job, [upload(m) for m in job["media"]])
            container = pub.create_ready(cfg, {**params, **({"is_made_with_ai": "true"} if post.get("ai_generated") else {})})
        try:
            body = _meta.final_post(f"{LABEL} threads_publish", f"{cfg.api_base}/{cfg.user_id}/threads_publish",
                                    cfg.token, {"creation_id": container})
            media_id = _meta.published_id(f"{LABEL} threads_publish", body, "id")
        except AmbiguousPublish as e:
            raise AmbiguousPublish(f"{e} (컨테이너 {container})", status=e.status, code=e.code, transient=True) from None
    info = _meta.best_effort("permalink 조회", lambda: pub.media_info(cfg, media_id), {})
    return Published(media_id, info.get("permalink"), {"container_id": container})


def check(env: Env) -> Mapping[str, Any]:
    cfg = config(env)
    with _meta.as_channel_error(f"{LABEL} 계정 조회", (cfg.token,)):
        return {**pub.profile(cfg), "limit": pub.publishing_limit(cfg),
                "media_host": _meta.media_provider(env, cfg.host_provider)}


def token_info(env: Env) -> TokenInfo:
    cfg = config(env)
    with _meta.as_channel_error(f"{LABEL} 토큰 조회", (cfg.token,)):
        return _meta.token_info_from(pub.token_scopes(cfg), True)


def refresh(env: Env) -> Mapping[str, str]:
    """60일 연장. 발급 24시간 후부터, 만료 전에만 가능. pub.refresh_token 은 .env 를 직접 쓰므로 부르지 않는다."""
    cfg = config(env)
    with _meta.as_channel_error(f"{LABEL} 토큰 연장", (cfg.token,)):
        return {"MKT_THREADS_TOKEN": call(cfg.api_host, cfg.token, "GET", "refresh_access_token",
                                          grant_type="th_refresh_token")["access_token"]}


def delete(env: Env, media_id: str) -> None:
    cfg = config(env)
    with _meta.as_channel_error(f"{LABEL} 삭제 (threads_delete 권한 필요. 콘솔 생성기 토큰에는 없음)", (cfg.token,)):
        if not pub.delete_thread(cfg, media_id).get("success"):
            raise ChannelError(f"{LABEL}: 삭제 확인 응답이 없음. 앱에서 확인 필요")


def metrics(env: Env, media_id: str) -> Mapping[str, float]:
    """shares 는 재게시 + 인용 + 공유의 합."""
    cfg = config(env)
    with _meta.as_channel_error(f"{LABEL} 지표 조회 (threads_manage_insights 권한 필요)", (cfg.token,)):
        got = _meta.insight_values(pub.get(cfg, f"{media_id}/insights", metric=",".join(METRICS)))
    groups = {"views": ("views",), "likes": ("likes",), "comments": ("replies",), "shares": ("reposts", "quotes", "shares")}
    return {k: float(sum(got[n] for n in names if n in got)) for k, names in groups.items() if any(n in got for n in names)}


CHANNEL = Channel(
    id="threads", label=LABEL,
    types={"text": (0, 0), "image": (1, 1), "carousel": (2, 20), "video": (1, 1)}, text_max=pub.TEXT_MAX,
    env=(
        EnvKey("MKT_THREADS_USER_ID", "토큰 발급 후 https://graph.threads.net/v1.0/me?fields=id,username 조회 결과의 id (Instagram ID 와 다름)", secret=False),
        EnvKey("MKT_THREADS_TOKEN", "앱 대시보드 > 이용 사례 > Threads API 액세스 > 설정 > 사용자 토큰 생성기. THAA 로 시작, 60일"),
        EnvKey("MKT_THREADS_MEDIA_HOST", "임시 공개 호스팅: uguu 또는 none. MKT_STORAGE_* 가 모두 있으면 무시하고 s3 사용",
               required=False, secret=False, default=DEFAULTS["MKT_THREADS_MEDIA_HOST"]),
        EnvKey("MKT_THREADS_API_HOST", "바꿀 필요 없음", required=False, secret=False, default=DEFAULTS["MKT_THREADS_API_HOST"]),
        EnvKey("MKT_THREADS_API_VERSION", "바꿀 필요 없음", required=False, secret=False, default=DEFAULTS["MKT_THREADS_API_VERSION"]),
        *_meta.STORAGE_ENV,
    ),
    setup_url="https://developers.facebook.com/apps/",
    setup_steps=(
        "Instagram 용 Meta 앱에서 이용 사례 추가 > 'Threads API 액세스'를 고른다 (새 앱 불필요).",
        "이용 사례 > Threads API 액세스 > 권한 및 기능에서 threads_content_publish, threads_manage_insights 를 추가한다.",
        "앱 역할 > 역할 > 사람 추가 > Threads 테스터에 본인 Threads 아이디를 넣는다.",
        "threads.com 웹 > 설정 > 설정 더 보기 > 웹사이트 권한 > 초대에서 수락한다 (계정은 공개 상태).",
        "이용 사례 > 설정 탭 > 사용자 토큰 생성기에서 토큰을 만들어 MKT_THREADS_TOKEN 에 넣는다.",
        "GET https://graph.threads.net/v1.0/me?fields=id,username 으로 id 를 조회해 MKT_THREADS_USER_ID 에 넣는다.",
        _meta.STORAGE_STEP,
    ),
    default_aspect="4x5", validate=validate, publish=publish, check=check, token_info=token_info, refresh=refresh,
    delete=delete, metrics=metrics,
)
