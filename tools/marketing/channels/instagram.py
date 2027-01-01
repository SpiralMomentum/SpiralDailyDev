"""Instagram 채널. 이미 실제 게시로 검증된 최상위 instagram 패키지를 감싼다 (절대 import 이므로 이 파일과 섞이지 않는다).

확인 문서 (2027-01-01):
- 게시 흐름, 캐러셀 최대 20: https://developers.facebook.com/docs/instagram-platform/content-publishing
- 컨테이너 필드, 캡션/영상 제한, is_ai_generated: https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media
- 지표: https://developers.facebook.com/docs/instagram-platform/reference/instagram-media/insights
- 삭제는 Facebook Login 방식만 지원: https://developers.facebook.com/docs/instagram-platform/reference/instagram-media
- 시스템 사용자 토큰 연장(fb_exchange_token): https://developers.facebook.com/docs/business-management-apis/system-users/install-apps-and-generate-tokens
- Unified login 토큰 만료는 앱 구성에 따름: https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login/authentication
미확인: 콘솔 "토큰 생성"으로 받은 EAA 토큰에 fb_exchange_token 연장이 적용되는지, Unified login 에서 is_ai_generated 가 받아들여지는지.

캡션의 링크는 눌리지 않으므로 post["link"] 는 본문에 붙이지 않는다.
"""
from __future__ import annotations

from typing import Any, Mapping

from channels import _meta
from common.hosting import is_url
from common.http_api import call
from hub.contract import AmbiguousPublish, Channel, ChannelError, Env, EnvKey, Post, Published, TokenInfo
from instagram import graph_api, publisher as pub
from instagram.config import DEFAULTS, Config, config_from

LABEL = "Instagram"
JOB_TYPE = {"image": "image", "carousel": "carousel", "video": "reel"}
VIDEO_MAX_BYTES, VIDEO_SECONDS = 300 * 1024 * 1024, (3, 900)
METRICS = ("views", "likes", "comments", "shares")
# 개수는 Channel.types 가 검사한다 (기존 check_count 는 캐러셀을 10장으로 제한)
VALIDATORS = tuple(v for v in pub.VALIDATORS if v is not pub.check_count)


def render_text(post: Post) -> str:
    text = post.get("text", "")
    return _meta.paragraphs(text, _meta.hashtags(text, post.get("tags")))


def to_job(post: Post) -> dict:
    o = post.get("options") or {}
    return {"type": JOB_TYPE[post["type"]], "media": list(post.get("media") or []), "caption": render_text(post),
            "share_to_feed": o.get("share_to_feed", True), **({"cover": o["cover"]} if o.get("cover") else {})}


def validate(post: Post) -> list:
    job = to_job(post)
    cover = job.get("cover")
    return [*pub.validate_job(job, VALIDATORS),
            *(["options.cover 는 영상 전용 https URL"] if cover and not (post["type"] == "video" and is_url(str(cover))) else []),
            *(e for m in job["media"] if pub.media_kind(m) == "video"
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
            container = pub.create_ready(cfg, {**params, **({"is_ai_generated": "true"} if post.get("ai_generated") else {})})
        try:
            body = _meta.final_post(f"{LABEL} media_publish", f"{cfg.graph_base}/{cfg.ig_user_id}/media_publish",
                                    cfg.token, {"creation_id": container})
            media_id = _meta.published_id(f"{LABEL} media_publish", body, "id")
        except AmbiguousPublish as e:
            # 2026-11-12 실측: 같은 컨테이너를 다시 게시해도 새 글이 생기지 않는다. 사람이 확인할 때 쓰도록 ID 를 남긴다
            raise AmbiguousPublish(f"{e} (컨테이너 {container})", status=e.status, code=e.code, transient=True) from None
    info = _meta.best_effort("permalink 조회", lambda: pub.media_info(cfg, media_id), {})
    return Published(media_id, info.get("permalink"), {"container_id": container})


def check(env: Env) -> Mapping[str, Any]:
    cfg = config(env)
    with _meta.as_channel_error(f"{LABEL} 계정 조회", (cfg.token,)):
        return {**pub.account_info(cfg), "limit": pub.publishing_limit(cfg),
                "media_host": _meta.media_provider(env, cfg.host_provider)}


def token_info(env: Env) -> TokenInfo:
    cfg = config(env)
    data = _meta.app_debug_token(env, cfg.graph_base, cfg.token, LABEL)
    if data is None:
        return TokenInfo(None, "만료 시각 알 수 없음. 조회하려면 MKT_META_APP_ID, MKT_META_APP_SECRET 필요")
    return _meta.token_info_from(data, True)


def refresh(env: Env) -> Mapping[str, str]:
    """새 토큰 값을 돌려준다. 만료 없는 토큰은 60일 토큰으로 바뀌지 않도록 건드리지 않고 빈 dict."""
    cfg = config(env)
    data = _meta.app_debug_token(env, cfg.graph_base, cfg.token, LABEL)
    if data is None:
        raise ChannelError(f"{LABEL}: 토큰 연장에는 MKT_META_APP_ID, MKT_META_APP_SECRET 필요")
    if data.get("is_valid") is False:
        raise ChannelError(f"{LABEL}: 토큰이 무효. 앱 대시보드에서 다시 발급")
    if not data.get("expires_at"):
        return {}
    secret = env["MKT_META_APP_SECRET"]
    with _meta.as_channel_error(f"{LABEL} 토큰 연장", (cfg.token, secret)):
        r = call(cfg.graph_base, "", "GET", "oauth/access_token", grant_type="fb_exchange_token",
                 client_id=env["MKT_META_APP_ID"], client_secret=secret, fb_exchange_token=cfg.token,
                 set_token_expires_in_60_days="true")
        return {"MKT_IG_TOKEN": r["access_token"]}


def delete(env: Env, media_id: str) -> None:
    cfg = config(env)
    with _meta.as_channel_error(f"{LABEL} 삭제 (Unified login 토큰은 API 삭제 미지원. 실패하면 앱에서 직접 삭제)", (cfg.token,)):
        if not pub.delete_media(cfg, media_id).get("success"):
            raise ChannelError(f"{LABEL}: 삭제 확인 응답이 없음. 앱에서 확인 필요")


def metrics(env: Env, media_id: str) -> Mapping[str, float]:
    cfg = config(env)
    with _meta.as_channel_error(f"{LABEL} 지표 조회 (instagram_manage_insights 권한 필요)", (cfg.token,)):
        got = _meta.insight_values(graph_api.get(cfg, f"{media_id}/insights", metric=",".join(METRICS)))
    return {k: float(got[k]) for k in METRICS if k in got}


CHANNEL = Channel(
    id="instagram", label=LABEL,
    types={"image": (1, 1), "carousel": (2, 20), "video": (1, 1)}, text_max=pub.CAPTION_MAX,
    env=(
        EnvKey("MKT_IG_USER_ID", "앱 대시보드 > 이용 사례 > Instagram API > API setup with Unified login > 2. 액세스 토큰 생성 표의 ID", secret=False),
        EnvKey("MKT_IG_TOKEN", "같은 표의 '토큰 생성'. EAA 로 시작"),
        EnvKey("MKT_IG_MEDIA_HOST", "임시 공개 호스팅: uguu 또는 none. MKT_STORAGE_* 가 모두 있으면 무시하고 s3 사용",
               required=False, secret=False, default=DEFAULTS["MKT_IG_MEDIA_HOST"]),
        EnvKey("MKT_IG_GRAPH_HOST", "바꿀 필요 없음", required=False, secret=False, default=DEFAULTS["MKT_IG_GRAPH_HOST"]),
        EnvKey("MKT_IG_GRAPH_VERSION", "바꿀 필요 없음", required=False, secret=False, default=DEFAULTS["MKT_IG_GRAPH_VERSION"]),
        *_meta.APP_ENV, *_meta.STORAGE_ENV,
    ),
    setup_url="https://developers.facebook.com/apps/",
    setup_steps=(
        "인스타그램 앱에서 계정을 프로페셔널(크리에이터 또는 비즈니스)로 바꾸고 공개로 둔다.",
        "developers.facebook.com 에서 개발자 등록 후 앱을 만들고 이용 사례 'Instagram에서 메시지 및 콘텐츠 관리'를 고른다.",
        "이용 사례 > Instagram API > 권한 및 기능에서 게시 권한(content_publish)과 기본 권한(basic), 지표용 insights 권한을 추가한다.",
        "'API setup with Unified login' 탭에서 비즈니스 포트폴리오를 연결한다 (무료).",
        "앱 역할에서 본인 계정을 Instagram 테스터로 추가하고 instagram.com 설정 > 앱 및 웹사이트 > 테스터 초대에서 수락한다.",
        "같은 탭 '2. 액세스 토큰 생성' 표의 ID 를 MKT_IG_USER_ID, '토큰 생성' 결과를 MKT_IG_TOKEN 에 넣는다.",
        "(선택) 앱 설정 > 기본 설정의 앱 ID 와 시크릿을 MKT_META_APP_ID, MKT_META_APP_SECRET 에 넣으면 만료를 확인한다.",
        _meta.STORAGE_STEP,
    ),
    default_aspect="4x5", validate=validate, publish=publish, check=check, token_info=token_info, refresh=refresh,
    delete=delete, metrics=metrics,
)
