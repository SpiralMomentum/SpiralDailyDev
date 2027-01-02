"""로컬 미디어 파일 -> Instagram이 가져갈 수 있는 공개 URL.

Instagram 게시 API는 파일 업로드를 받지 않고 공개 URL만 받는다.

제공자 (MKT_IG_MEDIA_HOST):
- uguu : uguu.se 임시 호스팅 (보존 약 3시간, 128MB). 테스트용. 2026-11-12 게시 성공 확인.
- none : 업로드하지 않음. job의 media에 https URL을 직접 넣어야 한다.
- s3   : S3 호환 저장소(Cloudflare R2, AWS S3, GCS XML 상호운용). MKT_STORAGE_* 설정 필요. 게시 후 delete_public_url 로 지운다.

2026-11-12 실패 사례 (사용 금지):
- catbox.moe : 업로드는 되지만 files.catbox.moe DNS 해석 실패, Meta 측 code 1 unknown error
- tmpfiles.org : /dl/ 링크가 HTML 페이지로 302 리다이렉트되어 이미지가 아님

s3 확인 문서 (2027-01-01):
- SigV4 헤더 서명과 예제 값: https://docs.aws.amazon.com/AmazonS3/latest/developerguide/sig-v4-header-based-auth.html
- path-style URL (세 저장소 공통): https://docs.aws.amazon.com/AmazonS3/latest/userguide/VirtualHosting.html ,
  https://developers.cloudflare.com/r2/api/s3/presigned-urls/ , https://docs.cloud.google.com/storage/docs/request-endpoints
- R2 리전 auto: https://developers.cloudflare.com/r2/api/s3/api/
- GCS HMAC 키 + AWS4-HMAC-SHA256, 서비스 s3, 리전 값 자유: https://docs.cloud.google.com/storage/docs/authentication/signatures
실제 저장소 업로드는 미확인 (계정 없음). 서명은 AWS 예제 값으로 검증했다.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping, Optional

from common.envfile import ENV_FILE, merge_sources, parse_env
from common.http_api import ApiError, log, with_retry

UA = "spiral-marketing-pipeline/1.0"
Env = Mapping[str, str]
Uploader = Callable[[Path, Optional[Env]], str]
STORAGE_KEYS = ("MKT_STORAGE_ENDPOINT", "MKT_STORAGE_BUCKET", "MKT_STORAGE_ACCESS_KEY", "MKT_STORAGE_SECRET_KEY",
                "MKT_STORAGE_PUBLIC_BASE")
KEY_PREFIX = "mkt-tmp/"  # 이 접두사 아래 객체만 만들고 지운다 (버킷 수명 주기 규칙도 여기에 건다)


# ---------------------------------------------------------------- 순수 함수

def is_url(s: str) -> bool:
    return s.startswith(("https://", "http://"))


def multipart(field: str, filename: str, content: bytes, boundary: str) -> tuple[bytes, str]:
    ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    head = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {ctype}\r\n\r\n").encode()
    return head + content + f"\r\n--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def check_media_response(url: str, final_url: str, ctype: str) -> str:
    if final_url != url:
        raise RuntimeError(f"공개 URL이 리다이렉트됨: {url} -> {final_url}")
    if not ctype.startswith(("image/", "video/")):
        raise RuntimeError(f"공개 URL이 미디어가 아님: content-type={ctype}")
    return ctype


def storage_missing(env: Env) -> list:
    return [k for k in STORAGE_KEYS if not env.get(k)]


def object_url(env: Env, key: str) -> str:
    """API 용 path-style 주소."""
    path = urllib.parse.quote(f"{env['MKT_STORAGE_BUCKET']}/{key}", safe="/-_.~")
    return f"{env['MKT_STORAGE_ENDPOINT'].rstrip('/')}/{path}"


def public_url(env: Env, key: str) -> str:
    return f"{env['MKT_STORAGE_PUBLIC_BASE'].rstrip('/')}/{key}"


def sigv4(method: str, url: str, headers: Mapping[str, str], payload_hash: str, *, access_key: str, secret_key: str,
          region: str, service: str = "s3") -> str:
    """AWS SigV4 Authorization 헤더 값 (순수 함수). url 경로는 이미 퍼센트 인코딩된 상태, headers 에 x-amz-date 필수."""
    u = urllib.parse.urlsplit(url)
    signed = {"host": u.netloc, **{k.lower(): " ".join(v.split()) for k, v in headers.items()}}
    names = ";".join(sorted(signed))
    query = "&".join(f"{urllib.parse.quote(k, safe='-_.~')}={urllib.parse.quote(v, safe='-_.~')}"
                     for k, v in sorted(urllib.parse.parse_qsl(u.query, keep_blank_values=True)))
    canonical = "\n".join([method, u.path or "/", query, *(f"{k}:{signed[k]}" for k in sorted(signed)), "", names, payload_hash])
    at = signed["x-amz-date"]
    scope = f"{at[:8]}/{region}/{service}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", at, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    key = f"AWS4{secret_key}".encode()
    for part in scope.split("/"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    return f"AWS4-HMAC-SHA256 Credential={access_key}/{scope},SignedHeaders={names},Signature={signature}"


def storage_request(env: Env, method: str, key: str, body: bytes, ctype: str, now: datetime) -> urllib.request.Request:
    """서명된 객체 요청 (순수 함수)."""
    url, digest = object_url(env, key), hashlib.sha256(body).hexdigest()
    headers = {"x-amz-date": now.strftime("%Y%m%dT%H%M%SZ"), "x-amz-content-sha256": digest,
               **({"Content-Type": ctype} if ctype else {})}
    auth = sigv4(method, url, headers, digest, access_key=env["MKT_STORAGE_ACCESS_KEY"],
                 secret_key=env["MKT_STORAGE_SECRET_KEY"], region=env.get("MKT_STORAGE_REGION") or "auto")
    return urllib.request.Request(url, data=body if method == "PUT" else None, method=method,
                                  headers={**headers, "User-Agent": UA, "Authorization": auth})


def storage_error(status: int, body: str) -> ApiError:
    """S3 오류 XML 에서 Code, Message 만 남긴다 (접근 키와 서명 원문이 함께 오기 때문)."""
    found = [m.group(1) for m in (re.search(f"<{t}>([^<]*)</{t}>", body) for t in ("Code", "Message")) if m]
    return ApiError(status, {"error": {"message": f"저장소 오류 {': '.join(found) or '(본문 없음)'}"}})


# ---------------------------------------------------------------- 부수효과

def storage_env(env: Optional[Env] = None) -> Env:
    """env 를 주지 않으면 .env 와 환경변수에서 읽는다 (기존 instagram/threads CLI 용)."""
    values = env if env is not None else merge_sources(
        parse_env(ENV_FILE.read_text(encoding="utf-8")) if ENV_FILE.exists() else {}, os.environ)
    missing = storage_missing(values)
    if missing:
        raise RuntimeError(f"저장소 설정 누락: {', '.join(missing)}")
    if not values["MKT_STORAGE_ENDPOINT"].startswith("https://") or not values["MKT_STORAGE_PUBLIC_BASE"].startswith("https://"):
        raise RuntimeError("MKT_STORAGE_ENDPOINT 와 MKT_STORAGE_PUBLIC_BASE 는 https:// 로 시작해야 함")
    return values


def storage_call(env: Env, method: str, key: str, body: bytes = b"", ctype: str = "") -> None:
    def once() -> dict:
        try:
            with urllib.request.urlopen(storage_request(env, method, key, body, ctype, datetime.now(timezone.utc)), timeout=300) as r:
                r.read()
            return {}
        except urllib.error.HTTPError as e:
            raise storage_error(e.code, e.read().decode(errors="replace")) from None
        except OSError as e:
            raise ApiError(599, {"error": {"message": f"저장소 연결 실패 ({type(getattr(e, 'reason', e)).__name__})"}}) from None
    with_retry(once, f"저장소 {method}", retries=2)  # PUT, DELETE 는 같은 키에 반복해도 결과가 같다


def upload_s3(path: Path, env: Optional[Env] = None) -> str:
    cfg = storage_env(env)
    key = f"{KEY_PREFIX}{secrets.token_urlsafe(32)}{path.suffix.lower()}"
    storage_call(cfg, "PUT", key, path.read_bytes(), mimetypes.guess_type(path.name)[0] or "application/octet-stream")
    return public_url(cfg, key)


def delete_public_url(url: str, env: Optional[Env] = None) -> bool:
    """upload_s3 가 만든 객체만 지운다. 대상이 아니면 아무것도 하지 않고 False."""
    values = merge_sources(env) if env is not None else None
    if values is not None and storage_missing(values):
        return False
    cfg = storage_env(values)
    base = public_url(cfg, KEY_PREFIX)
    name = url[len(base):] if url.startswith(base) else ""
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}(\.[a-z0-9]{1,5})?", name):
        return False
    storage_call(cfg, "DELETE", KEY_PREFIX + name)
    return True


def upload_uguu(path: Path, env: Optional[Env] = None) -> str:
    body, ctype = multipart("files[]", path.name, path.read_bytes(), uuid.uuid4().hex)
    req = urllib.request.Request("https://uguu.se/upload", data=body, method="POST",
                                 headers={"Content-Type": ctype, "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.loads(resp.read().decode())
    if not data.get("success"):
        raise RuntimeError(f"uguu 업로드 실패: {data}")
    return data["files"][0]["url"]


def upload_none(path: Path, env: Optional[Env] = None) -> str:
    raise RuntimeError(f"MKT_IG_MEDIA_HOST=none 인데 로컬 파일이 지정됨: {path}")


UPLOADERS: Mapping[str, Uploader] = {"uguu": upload_uguu, "none": upload_none, "s3": upload_s3}


def verify_public_url(url: str) -> str:
    """URL이 리다이렉트 없이 이미지/영상 바이트를 돌려주는지 확인. content-type 반환."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Range": "bytes=0-1023"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        resp.read(1024)
        return check_media_response(url, resp.geturl(), resp.headers.get("Content-Type", ""))


def verify_or_discard(url: str, provider: str, env: Optional[Env]) -> str:
    """업로드 직후 확인. 공개되지 않은 s3 객체는 남기지 않는다."""
    try:
        return verify_public_url(url)
    except (OSError, RuntimeError) as e:
        if provider != "s3":
            raise
        try:
            delete_public_url(url, env)
        except (ApiError, RuntimeError) as gone:
            log(f"저장소 정리 실패: {gone}")
        raise RuntimeError(f"업로드한 파일을 공개 주소로 읽을 수 없음. MKT_STORAGE_PUBLIC_BASE 와 버킷 공개 설정 확인 ({e})") from None


def to_public_url(media: str, provider: str, env: Optional[Env] = None) -> str:
    """env: s3 설정. 생략하면 .env 와 환경변수에서 읽는다."""
    if is_url(media):
        verify_public_url(media)
        return media
    path = Path(media)
    if not path.exists():
        raise FileNotFoundError(media)
    uploader = UPLOADERS.get(provider)
    if uploader is None:
        raise RuntimeError(f"알 수 없는 MKT_IG_MEDIA_HOST: {provider}")
    url = uploader(path, env)
    log(f"업로드 {path.name} -> {url} ({verify_or_discard(url, provider, env)})")
    return url
