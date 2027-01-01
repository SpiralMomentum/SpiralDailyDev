"""수동 채널. API 게시 없이 패키지(hub/package.py)만 만든다.

근거: doc/00_마케팅/마케팅 마스터 문서.md 2, 3, 5, 6.3, 7장과 아래 공식 문서 (2027-01-01 확인)
- TikTok 오버레이 금지: https://developers.tiktok.com/doc/content-sharing-guidelines
- TikTok 캡션 2200 (UTF-16): https://developers.tiktok.com/doc/content-posting-api-reference-direct-post
- Product Hunt 이름 40, 태그라인 60, 설명 500, 이미지 1개 이상, 1270x760: https://help.producthunt.com/en/articles/17834537-4-build-your-product-page
- 클리앙 직접홍보 게시판: https://www.clien.net/service/board/rule/10707409
미확인(공식 문서에서 찾지 못함, 값은 내부 상한): Reddit 제목 300자와 본문, 네이버 블로그·티스토리·브런치·Medium·
디시인사이드·클리앙·카카오톡 채널의 글자 수와 이미지 개수, Product Hunt 이미지 최대 개수.
"""
from __future__ import annotations

import re
from typing import Callable, Mapping

from hub.contract import Channel, Post

HASHTAG_CHANNELS = frozenset({"tiktok", "naver_blog", "tistory", "brunch", "kakao"})
NO_LINK_CHANNELS = frozenset({"tiktok"})   # 캡션 링크는 눌리지 않고, 홍보 링크는 가이드라인 위반 소지
TITLE_MAX: Mapping[str, int] = {"reddit": 300, "producthunt": 60, "naver_blog": 100, "tistory": 100, "brunch": 60,
                                "clien": 60, "dcinside": 40, "medium": 100}


def render_text(post: Post) -> str:
    """붙여 넣을 본문: 본문 + 링크 + 해시태그. 모든 수동 채널이 함께 쓴다."""
    ch = post.get("channel", "")
    tags = " ".join(f"#{t.lstrip('#')}" for t in post.get("tags") or []) if ch in HASHTAG_CHANNELS else ""
    link = "" if ch in NO_LINK_CHANNELS else post.get("link") or ""
    return "\n\n".join(p for p in ((post.get("text") or "").strip(), link, tags) if p)


def utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _title(post: Post, cid: str) -> list:
    title = (post.get("title") or "").strip()
    return [e for e in (not title and "제목이 비어 있음",
                        len(title) > TITLE_MAX[cid] and f"제목 {len(title)}자 > {TITLE_MAX[cid]}") if e]


def _tiktok(post: Post) -> list:
    n = utf16_len(render_text(post))
    return [e for e in (n > 2200 and f"TikTok: 캡션 {n} > 2200 (UTF-16)",
                        post.get("link") and "TikTok: 홍보 링크를 넣지 않는다 (link 를 비울 것)") if e]


def _clien(post: Post) -> list:
    bad = sorted(set(re.findall(r"[^\w\s,.?()\-]", post.get("title") or "")))
    return [f"클리앙: 제목에 특수문자 사용 불가 ({' '.join(bad)})"] if bad else []


def _validator(cid: str, label: str, text_max: int) -> Callable[[Post], list]:
    extra = {"tiktok": _tiktok, "clien": _clien}.get(cid, lambda p: [])

    def validate(post: Post) -> list:
        size = len(render_text({**post, "channel": cid}))
        return ([f"{label}: {e}" for e in _title(post, cid)] if cid in TITLE_MAX else []) \
            + ([f"{label}: 링크·태그 포함 {size}자 > {text_max}"] if cid != "tiktok" and size > text_max else []) \
            + extra({**post, "channel": cid})
    return validate


def _channel(cid: str, label: str, types: dict, text_max: int, aspect: str, url: str, *steps: str) -> Channel:
    return Channel(id=cid, label=label, types=types, text_max=text_max, manual=True, publish=None, setup_url=url,
                   default_aspect=aspect, setup_steps=steps, validate=_validator(cid, label, text_max))


_ARTICLE = {"article": (0, 20)}

CHANNELS = (
    _channel("tiktok", "TikTok", {"video": (1, 1), "carousel": (2, 35), "image": (1, 1)}, 2200, "9x16",
             "https://www.tiktok.com/upload",
             "영상이나 사진에 로고, 워터마크, 홍보 문구, 링크를 덧입히지 않는다. 다른 채널용 소재를 그대로 쓰지 않는다.",
             "앱이나 웹에서 직접 올린다. 본인 계정 자동 업로드는 API 허용 용도가 아니다.",
             "실사형 AI 합성 소재를 썼다면 AI 생성 콘텐츠 표시를 켠다.",
             "브랜드나 제품 홍보라면 콘텐츠 공개 설정을 확인한다 (현재 화면 기준 위치는 미확인)."),
    _channel("reddit", "Reddit", {"image": (1, 1), "text": (0, 0)}, 40000, "1x1", "https://www.reddit.com/submit",
             "올리려는 서브레딧의 규칙에서 자기 홍보 허용 여부와 요일 제한을 먼저 확인한다.",
             "같은 글이나 비슷한 글을 여러 서브레딧에 반복해 올리지 않는다.",
             "만든 사람임을 글에서 밝힌다.",
             "제목은 게시 후 바꿀 수 없으므로 올리기 전에 다시 읽는다 (미확인)."),
    _channel("producthunt", "Product Hunt", {"carousel": (1, 8)}, 500, "16x9", "https://www.producthunt.com/posts/new",
             "회사 계정이 아닌 개인 계정으로 올린다.",
             "이름은 앱 이름만 40자 이하, 제목.txt 는 태그라인 60자 이하, 문구.txt 는 설명 500자 이하 칸에 넣는다.",
             "이미지는 1개 이상(권장 1270x760), 정사각 로고(권장 240x240, 2MB 이하)를 따로 준비한다.",
             "추천(upvote)을 부탁하지 않고 의견을 부탁한다.",
             "영어 사용자가 많으므로 필요하면 영어로 옮겨 올린다."),
    _channel("naver_blog", "네이버 블로그", _ARTICLE, 20000, "1x1", "https://blog.naver.com",
             "글쓰기 API 는 2020-05-06 종료됐다. 스마트에디터에 붙여 넣는다.",
             "이미지는 번호 순서대로 문단 사이에 넣는다.",
             "다른 블로그(티스토리, 브런치)에 쓴 글을 그대로 복사하지 않는다."),
    _channel("tistory", "티스토리", _ARTICLE, 20000, "1x1", "https://www.tistory.com",
             "Open API 는 2024-02 종료됐다. 편집기에 붙여 넣는다.",
             "이미지는 번호 순서대로 넣고 대체 텍스트를 적는다.",
             "네이버 블로그와 같은 글을 올리지 않는다."),
    _channel("brunch", "브런치", _ARTICLE, 20000, "1x1", "https://brunch.co.kr",
             "작가 승인이 된 계정에서만 발행할 수 있다.",
             "홍보 글보다 만든 과정을 담은 글로 다듬어 올린다."),
    _channel("clien", "클리앙", {"article": (0, 5)}, 5000, "1x1", "https://www.clien.net/service/board/rule/10707409",
             "직접홍보 게시판에만 올린다. 다른 게시판의 홍보와 일반 회원을 가장한 홍보는 금지다.",
             "직접홍보 게시판은 기업회원만 쓸 수 있다. 신청서 작성, 입금, 관리자 승인을 먼저 마친다.",
             "새 글은 하루 한 번만 올린다. 신청한 상품만 홍보한다.",
             "제목에 특수문자나 자극적인 표현을 쓰지 않는다."),
    _channel("dcinside", "디시인사이드", {"image": (1, 5), "text": (0, 0)}, 5000, "1x1", "https://gall.dcinside.com",
             "갤러리 공지에서 홍보 허용 여부를 확인한다. 금지된 갤러리에는 올리지 않는다.",
             "만든 사람임을 밝히고, 같은 글을 여러 갤러리에 반복하지 않는다."),
    _channel("medium", "Medium", _ARTICLE, 20000, "1x1", "https://medium.com/new-story",
             "API 는 신규 통합을 받지 않는다. 편집기에 붙여 넣는다.",
             "Dev.to 에 올린 글과 같은 내용이면 고쳐 쓰거나 원문 주소(canonical)를 지정한다."),
    _channel("kakao", "카카오톡 채널", {"image": (1, 1), "text": (0, 0)}, 1000, "1x1", "https://center-pf.kakao.com",
             "채널 관리자센터에서 소식(포스트)으로 직접 발행한다.",
             "메시지로 보내려면 광고성 정보는 08:00~20:50 에만 보낼 수 있다. 메시지 발송은 건당 과금이다.",
             "자동 발송(브랜드 메시지)은 공식 딜러사 계약이 필요하다."),
)
