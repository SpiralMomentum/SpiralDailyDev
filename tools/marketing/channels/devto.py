"""Dev.to 글 게시 (Forem API V1).

확인한 문서 (2027-01-01):
- https://developers.forem.com/api/v1 (같은 내용의 swagger/v1/api_v1.json) : POST /api/articles, PUT /api/articles/{id},
  GET /api/articles/me/published, GET /api/users/me, api-key 헤더, ai_disclosure_level, main_image 는 절대 URL
- https://github.com/forem/forem/blob/main/app/models/article.rb, tag.rb : 본문 800KB, 제목 128자(공백 제외), 태그 4개,
  태그 이름은 글자·숫자 30자 이하, 태그 합계 126자. 본문 front matter 가 API 값보다 우선함
- https://github.com/forem/forem/blob/main/app/lib/api_constraints.rb : V1 은 Accept 헤더로 고른다
삭제 API 는 없다. delete 는 published=false 로 비공개 초안으로 되돌린다.
멱등 키는 문서에 없다.
"""
from __future__ import annotations

from typing import Any, Mapping

from channels import _simple as s
from hub import rest
from hub.contract import Channel, Env, EnvKey, Post, Published, TokenInfo

API = "https://dev.to/api"
BODY_MAX, TITLE_MAX, TAGS_MAX, TAG_LEN, TAGS_LEN = 800 * 1024, 128, 4, 30, 126
AI_LEVELS = ("not_disclosed", "no_ai", "some_ai", "fully_autonomous")


def render_text(post: Post) -> str:
    """마크다운 본문. 링크는 끝에 붙이고 태그는 별도 필드로 보낸다."""
    return s.compose(post, tags=False)


def tag_names(post: Post) -> list:
    return [str(t).lstrip("#").strip().lower() for t in post.get("tags") or ()]


def _media_error(m: str) -> Any:
    if s.is_url(m):
        return not m.startswith("https://") and "Dev.to: 커버는 https URL 이어야 함"
    return "Dev.to: 커버는 공개 https 이미지 URL 만 가능 (로컬 파일 불가). 이미지를 공개 위치에 올린 뒤 주소를 넣거나 커버를 빼세요"


def validate(post: Post) -> list:
    body, title, tags, opt = render_text(post), post.get("title") or "", tag_names(post), s.options(post)
    bad = [t for t in tags if not t.isalnum() or len(t) > TAG_LEN]
    size, canonical = len(body.encode()), opt.get("canonical_url")
    return [e for e in (
        not title.strip() and "Dev.to: 제목(title)이 필요함",
        len("".join(title.split())) > TITLE_MAX and f"Dev.to: 제목은 공백 제외 {TITLE_MAX}자 이하",
        not post.get("text", "").strip() and "Dev.to: 본문이 비어 있음",
        size > BODY_MAX and f"Dev.to: 본문 {size:,}바이트 > {BODY_MAX:,}",
        body.startswith("---") and "Dev.to: 본문을 --- (front matter)로 시작할 수 없음. 제목·태그·공개 여부를 덮어쓴다",
        len(tags) > TAGS_MAX and f"Dev.to: 태그는 최대 {TAGS_MAX}개 (현재 {len(tags)})",
        bad and f"Dev.to: 태그는 글자·숫자만 {TAG_LEN}자 이하 ({', '.join(bad)})",
        len(", ".join(tags)) > TAGS_LEN and f"Dev.to: 태그 합계는 {TAGS_LEN}자 이하",
        not isinstance(opt.get("published", True), bool) and "Dev.to: options.published 는 true/false",
        canonical and not str(canonical).startswith("https://") and "Dev.to: options.canonical_url 은 https URL",
        opt.get("ai_disclosure_level", "some_ai") not in AI_LEVELS
        and f"Dev.to: options.ai_disclosure_level 은 {', '.join(AI_LEVELS)} 중 하나",
        *(_media_error(m) for m in post.get("media") or ()),
    ) if e]


def payload(post: Post) -> dict:
    """승인을 거쳐 게시하므로 published 기본값은 true. AI 로 만든 글은 some_ai 로 표시한다."""
    opt = s.options(post)
    article = {"title": post["title"].strip(), "body_markdown": render_text(post), "published": opt.get("published", True),
               "tags": tag_names(post), "main_image": next(iter(post.get("media") or ()), None),
               "ai_disclosure_level": opt.get("ai_disclosure_level") or ("some_ai" if post.get("ai_generated") else None),
               **{k: opt.get(k) for k in ("canonical_url", "description", "series")}}
    return {"article": {k: v for k, v in article.items() if v is not None}}


def _call(env: Env, method: str, path: str, **kw: Any) -> rest.Response:
    key = s.setting(env, "MKT_DEVTO_API_KEY")
    return rest.request(method, API + path, secrets=[key],
                        headers={"api-key": key, "Accept": "application/vnd.forem.api-v1+json"}, **kw)


def publish(env: Env, post: Post) -> Published:
    label, body = "Dev.to 게시", payload(post)
    data = s.parsed(_call(env, "POST", "/articles", label=label, json=body, final=True), label, need=("id",), final=True)
    return Published(str(data["id"]), data.get("url"), {} if body["article"]["published"] else {"draft": True})


def check(env: Env) -> Mapping[str, Any]:
    me = s.parsed(_call(env, "GET", "/users/me", label="Dev.to 계정 조회", retries=2), "Dev.to 계정 조회", need=("id",))
    return {"username": me.get("username"), "name": me.get("name")}


def delete(env: Env, media_id: str) -> None:
    _call(env, "PUT", f"/articles/{int(media_id)}", label="Dev.to 비공개 전환", json={"article": {"published": False}})


def metrics(env: Env, media_id: str) -> Mapping[str, float]:
    """조회수는 본인 글 목록에만 있다. 최근 100건에 없으면 공개 조회로 반응과 댓글만 얻는다."""
    label = "Dev.to 지표"
    mine = s.parsed(_call(env, "GET", "/articles/me/published", label=label, query={"per_page": 100}, retries=2), label)
    d = next((a for a in mine if str(a.get("id")) == media_id), None) or s.parsed(
        _call(env, "GET", f"/articles/{int(media_id)}", label=label, retries=2), label, need=("id",))
    found = {"views": d.get("page_views_count"), "likes": d.get("public_reactions_count"), "comments": d.get("comments_count")}
    return {k: v for k, v in found.items() if v is not None}


CHANNEL = Channel(
    id="devto", label="Dev.to", types={"article": (0, 1)}, text_max=BODY_MAX,
    env=(EnvKey("MKT_DEVTO_API_KEY", "dev.to 설정 > Extensions > DEV API Keys 에서 생성"),),
    setup_url="https://dev.to/settings/extensions",
    setup_steps=("dev.to 에 가입하고 프로필을 채운다",
                 "설정 > Extensions 의 DEV API Keys 에서 설명을 넣고 Generate API Key 를 누른다",
                 "만들어진 키를 MKT_DEVTO_API_KEY 에 넣는다",
                 "python -m hub check devto 로 계정을 확인한다. 글은 광고가 아니라 개발기 형식으로 쓴다"),
    default_aspect="16x9", validate=validate, publish=publish, check=check, delete=delete, metrics=metrics,
    token_info=lambda env: TokenInfo(None, "문서에 만료 언급 없음. 설정에서 키를 지우면 무효"),
)
