"""채널 규약. 채널 모듈 channels/<id>.py 는 `CHANNEL = Channel(...)` 하나를 노출한다.

Env 는 키 -> 값 dict (기본값 < .env < 환경변수). 채널은 os.environ 을 직접 읽지 않는다.
publish 에 오는 post["media"] 는 로컬 절대 경로 문자열 또는 https URL 이다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

Env = Mapping[str, str]
Post = Mapping[str, Any]
POST_TYPES = ("text", "image", "carousel", "video", "article")


class ChannelError(RuntimeError):
    """게시되지 않았음이 확실한 오류. 메시지에 토큰·비밀 URL을 넣지 않는다."""

    def __init__(self, message: str, *, status: int = 0, code: Any = None, transient: bool = False,
                 retry_after: Optional[float] = None):
        super().__init__(message)
        self.status, self.code, self.transient, self.retry_after = status, code, transient, retry_after


class AmbiguousPublish(ChannelError):
    """최종 게시 요청을 보냈으나 결과를 모름(타임아웃, 5xx). 자동 재시도하면 이중 게시 위험."""


@dataclass(frozen=True)
class EnvKey:
    name: str
    help: str            # 어디서 발급하는지 한 줄 (한국어)
    required: bool = True
    secret: bool = True
    default: str = ""


@dataclass(frozen=True)
class Published:
    media_id: str
    permalink: Optional[str] = None
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TokenInfo:
    expires_at: Optional[str]       # ISO 8601 UTC. None = 만료 없음 또는 알 수 없음 (note 에 구분)
    note: str = ""
    refreshable: bool = False


@dataclass(frozen=True)
class Channel:
    id: str
    label: str
    types: Mapping[str, tuple]                        # type -> (media 최소, 최대)
    text_max: int
    env: tuple = ()                                   # EnvKey 들
    setup_url: str = ""                               # 발급 콘솔
    setup_steps: tuple = ()                           # 온보딩 순서 (한국어 문장)
    own_length: bool = False                          # True 면 글자 수를 validate 가 직접 센다 (URL 축약, 결합 문자)
    manual: bool = False                              # True 면 API 게시 없이 패키지만 생성
    default_aspect: str = "4x5"                       # 소재 생성이 고를 비율: 4x5 | 1x1 | 9x16 | 16x9 | 2x3
    validate: Callable[[Post], list] = lambda post: []           # 채널 고유 검증 (순수, 오류 문자열 목록)
    publish: Optional[Callable[[Env, Post], Published]] = None
    check: Optional[Callable[[Env], Mapping[str, Any]]] = None    # 계정 조회 (읽기 전용)
    token_info: Optional[Callable[[Env], TokenInfo]] = None       # 만료 시각 (읽기 전용)
    refresh: Optional[Callable[[Env], Mapping[str, str]]] = None  # 새 토큰 값 {환경변수: 값}. 저장은 호출자가 한다
    delete: Optional[Callable[[Env, str], None]] = None           # media_id 삭제
    metrics: Optional[Callable[[Env, str], Mapping[str, float]]] = None  # {"views","likes","comments","shares","clicks"} 중 가능한 것


def missing_env(ch: Channel, env: Env) -> list:
    return [k.name for k in ch.env if k.required and not env.get(k.name)]


def text_length(text: str) -> int:
    return len(text)


def validate_post(ch: Channel, post: Post) -> list:
    """모든 채널 공통 검증 + 채널 고유 검증 (순수 함수, 파일 존재 확인 제외)."""
    kind, n = post.get("type"), len(post.get("media") or [])
    if kind not in ch.types:
        return [f"{ch.label}: 지원하지 않는 type {kind} (가능: {', '.join(ch.types)})"]
    lo, hi = ch.types[kind]
    size = text_length(post.get("text", ""))
    return [e for e in (
        not lo <= n <= hi and f"{ch.label}: {kind} 는 media {lo}~{hi}개 필요 (현재 {n})",
        not ch.own_length and size > ch.text_max and f"{ch.label}: 본문 {size}자 > {ch.text_max}",
        kind == "text" and not post.get("text", "").strip() and f"{ch.label}: 본문이 비어 있음",
    ) if e] + list(ch.validate(post))
