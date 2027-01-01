"""Meta 계열(Instagram, Threads, Facebook) 공통 도우미.

확인 문서 (2027-01-01):
- debug_token: https://developers.facebook.com/docs/graph-api/reference/debug_token/ (앱 토큰 또는 앱 개발자의 사용자 토큰 필요)
- 앱 토큰 형식 "앱ID|앱시크릿": https://developers.facebook.com/docs/facebook-login/guides/access-tokens/
미확인: expires_at 이 0 일 때의 의미는 문서에 없다. 만료 없음으로 표시하되 note 에 남긴다.
"""
from __future__ import annotations

import contextlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Optional

from common import hosting
from common.hosting import is_url
from common.http_api import ApiError, call, logger
from hub import rest
from hub.contract import AmbiguousPublish, ChannelError, Env, EnvKey, TokenInfo

log = logger("meta")
UNSURE_CODES = frozenset({-1, 1, 2})  # Graph "알 수 없는 오류" 계열: 4xx 로 와도 처리 여부를 단정하지 않는다

STORAGE_ENV = (
    EnvKey("MKT_STORAGE_ENDPOINT", "S3 호환 API 주소. R2: https://<계정ID>.r2.cloudflarestorage.com, "
           "AWS: https://s3.<리전>.amazonaws.com, GCS: https://storage.googleapis.com", required=False, secret=False),
    EnvKey("MKT_STORAGE_BUCKET", "버킷 이름", required=False, secret=False),
    EnvKey("MKT_STORAGE_REGION", "R2 는 auto, AWS S3 는 실제 리전 (예: ap-northeast-2)", required=False, secret=False, default="auto"),
    EnvKey("MKT_STORAGE_ACCESS_KEY", "R2 > API 토큰 관리 > Object Read & Write 토큰의 Access Key ID (GCS 는 HMAC 키)", required=False),
    EnvKey("MKT_STORAGE_SECRET_KEY", "같은 화면의 Secret Access Key", required=False),
    EnvKey("MKT_STORAGE_PUBLIC_BASE", "버킷을 공개로 읽는 주소. R2 는 버킷 설정의 사용자 지정 도메인 또는 r2.dev 주소", required=False, secret=False),
)
APP_ENV = (
    EnvKey("MKT_META_APP_ID", "developers.facebook.com > 내 앱 > 앱 설정 > 기본 설정 > 앱 ID. 토큰 만료 조회용", required=False, secret=False),
    EnvKey("MKT_META_APP_SECRET", "같은 화면의 앱 시크릿 코드", required=False),
)
STORAGE_STEP = ("(선택, 운영 권장) 공개 버킷을 만들고 MKT_STORAGE_* 를 채우면 임시 호스팅 uguu 대신 사용한다. "
                "게시 후 자동 삭제되며, 남은 파일을 위해 mkt-tmp/ 접두사에 1일 만료 수명 주기 규칙을 건다.")


# ---------------------------------------------------------------- 순수 함수

def mask(text: str, secrets: Iterable[str]) -> str:
    for s in (s for s in secrets if s):
        text = text.replace(s, "***")
    return text


def hashtags(text: str, tags: Iterable[str]) -> str:
    """본문에 이미 있는 태그를 뺀 해시태그 줄."""
    have = {w.lower() for w in text.split() if w.startswith("#")}
    made = ("#" + "".join(str(t).lstrip("#").split()) for t in tags or ())
    return " ".join(t for t in dict.fromkeys(made) if len(t) > 1 and t.lower() not in have)


def paragraphs(*parts: str) -> str:
    return "\n\n".join(p for p in (x.strip() for x in parts) if p)


def media_provider(env: Env, configured: str) -> str:
    return configured if hosting.storage_missing(env) else "s3"


def insight_values(payload: Mapping[str, Any]) -> dict:
    """insights 응답 -> {지표: 값}. 값은 숫자 또는 종류별 dict."""
    def value(row: Mapping[str, Any]) -> Any:
        return (row.get("total_value") or (row.get("values") or [{}])[-1]).get("value")
    return {r["name"]: value(r) for r in payload.get("data") or [] if value(r) is not None}


def token_info_from(data: Mapping[str, Any], refreshable: bool) -> TokenInfo:
    exp = data.get("expires_at")
    at = datetime.fromtimestamp(exp, timezone.utc).isoformat() if exp else None
    note = ("유효하지 않은 토큰. 다시 발급 필요" if data.get("is_valid") is False
            else "" if exp else "만료 없음 (expires_at=0)" if exp == 0 else "만료 시각이 응답에 없음")
    return TokenInfo(at, note, refreshable and bool(exp) and data.get("is_valid") is not False)


# ---------------------------------------------------------------- 부수효과

@contextlib.contextmanager
def as_channel_error(label: str, secrets: Iterable[str]) -> Iterator[None]:
    """최종 게시 전 단계와 읽기 호출용: 모든 예외를 '게시되지 않음' ChannelError 로 바꾼다."""
    secrets = tuple(secrets)
    try:
        yield
    except ChannelError:
        raise
    except ApiError as e:
        raise ChannelError(f"{label}: {mask(str(e), secrets)}", status=e.status, code=e.code, transient=e.transient) from None
    except Exception as e:  # noqa: BLE001 - 아직 게시 호출 전이므로 원인과 무관하게 게시되지 않았다
        raise ChannelError(f"{label}: {type(e).__name__}: {mask(str(e), secrets)}",
                           transient=isinstance(e, TimeoutError)) from None


@contextlib.contextmanager
def hosted(env: Env, configured: str) -> Iterator[Callable[[str], str]]:
    """로컬 파일 -> 공개 URL 함수를 주고, 끝나면 올린 객체를 지운다.

    게시 여부가 불명확하면 Meta 가 아직 읽는 중일 수 있어 지우지 않는다 (버킷 수명 주기 규칙이 정리).
    """
    provider, urls = media_provider(env, configured), []
    if provider != "s3" and len(hosting.storage_missing(env)) < len(hosting.STORAGE_KEYS):
        log(f"MKT_STORAGE_* 일부 누락 ({', '.join(hosting.storage_missing(env))}) -> {provider} 사용")

    def upload(media: str) -> str:
        url = hosting.to_public_url(media, provider, env)
        if provider == "s3" and not is_url(media):
            urls.append(url)
        return url
    keep = False
    try:
        yield upload
    except AmbiguousPublish:
        keep = True
        raise
    finally:
        for u in () if keep else urls:
            best_effort("저장소 정리", lambda u=u: hosting.delete_public_url(u, env))


def best_effort(label: str, fn: Callable[[], Any], default: Any = None) -> Any:
    """게시 성공 뒤의 부가 작업. 실패해도 게시 결과를 바꾸지 않는다."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        log(f"{label} 실패 (무시): {type(e).__name__}")
        return default


def final_post(label: str, url: str, token: str, form: Mapping[str, Any], *, files: Iterable[tuple] = (),
               timeout: float = 60) -> dict:
    """재시도 없는 최종 게시 호출. 거절이 확실하면 ChannelError, 아니면 AmbiguousPublish."""
    r = rest.request("POST", url, label=label, form={**form, "access_token": token}, files=files, timeout=timeout,
                     ok=range(200, 500), final=True, secrets=[token])
    try:
        body = r.json()
    except ValueError:
        body = None
    body = body if isinstance(body, dict) else {}
    err = body.get("error")
    err = err if isinstance(err, dict) else {"message": str(err)} if err else {}
    if r.status < 300 and not err and body:
        return body
    code = err.get("code")
    unsure = r.status < 300 or r.status == 408 or bool(err.get("is_transient")) or code in UNSURE_CODES
    detail = mask(" ".join(str(err[k]) for k in ("message", "error_user_msg") if err.get(k)) or "응답 본문 해석 불가", [token])
    raise (AmbiguousPublish if unsure else ChannelError)(
        f"{label}: HTTP {r.status} code={code} {detail}", status=r.status, code=code, transient=unsure or r.status == 429)


def published_id(label: str, body: Mapping[str, Any], *keys: str) -> str:
    found = next((str(body[k]) for k in keys if body.get(k)), None)
    if not found:
        raise AmbiguousPublish(f"{label}: 성공 응답에 게시물 ID 가 없음")
    return found


def app_debug_token(env: Env, base: str, token: str, label: str) -> Optional[dict]:
    """앱 ID/시크릿이 있을 때만 조회. 없으면 None."""
    app_id, secret = env.get("MKT_META_APP_ID"), env.get("MKT_META_APP_SECRET")
    if not (app_id and secret):
        return None
    with as_channel_error(f"{label} 토큰 조회", (token, secret)):
        return dict(call(base, f"{app_id}|{secret}", "GET", "debug_token", input_token=token).get("data") or {})


def video_meta(path: str) -> dict:
    """{"duration", "size": (w, h)}. 읽을 수 없으면 ValueError."""
    import imageio_ffmpeg
    try:
        frames = imageio_ffmpeg.read_frames(path)
        try:
            meta = next(frames)
        finally:
            frames.close()
        return {"duration": float(meta["duration"]), "size": tuple(meta["size"])}
    except Exception as e:  # noqa: BLE001 - ffmpeg 오류 종류가 다양하다
        raise ValueError(type(e).__name__) from None


def video_errors(media: str, *, max_bytes: int, seconds: tuple) -> list:
    """로컬 영상의 용량과 길이 검사. URL 은 건너뛴다."""
    p = Path(media)
    if is_url(media) or not p.is_file():
        return []
    size = p.stat().st_size
    if size > max_bytes:
        return [f"{p.name}: {size} bytes > {max_bytes}"]
    try:
        sec = video_meta(media)["duration"]
    except ValueError:
        return [f"{p.name}: 영상을 읽을 수 없음"]
    return [] if seconds[0] <= sec <= seconds[1] else [f"{p.name}: 길이 {sec:.1f}초 (허용 {seconds[0]}~{seconds[1]}초)"]
