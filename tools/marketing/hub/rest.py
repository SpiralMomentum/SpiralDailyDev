"""신규 채널용 HTTP. 표준 라이브러리만 쓴다.

request() 는 기본적으로 재시도하지 않는다. 읽기·업로드처럼 반복해도 안전한 호출만 retries 를 준다.
최종 게시 호출은 final=True: 타임아웃·5xx 를 AmbiguousPublish 로 올린다 (이중 게시 방지).
오류 메시지에는 label 만 쓴다. URL(토큰이 들어갈 수 있음)은 넣지 않으며, 응답 본문에서도 secrets 를 가린다.
테스트는 hub.rest.transport 를 mock.patch 한다: transport(Request, timeout) -> Response
"""
from __future__ import annotations

import http.client
import json as jsonlib
import mimetypes
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

from hub.contract import AmbiguousPublish, ChannelError

UA = "marketing-hub/1.0"


@dataclass(frozen=True)
class Response:
    status: int
    headers: Mapping[str, str]  # 키는 소문자
    body: bytes

    def json(self) -> Any:
        return jsonlib.loads(self.body or b"{}")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None:
        return None  # 인증 헤더가 다른 호스트로 새지 않게 한다. 3xx 는 Response 로 돌려준다


_opener = urllib.request.build_opener(_NoRedirect)


def transport(req: urllib.request.Request, timeout: float) -> Response:
    """유일한 네트워크 지점. 4xx/5xx 도 Response 로 돌려준다. 연결 실패는 OSError."""
    try:
        with _opener.open(req, timeout=timeout) as r:
            return Response(r.status, {k.lower(): v for k, v in r.headers.items()}, r.read())
    except urllib.error.HTTPError as e:
        return Response(e.code, {k.lower(): v for k, v in e.headers.items()}, e.read())


def multipart(fields: Mapping[str, Any], files: Iterable[tuple]) -> tuple:
    """files: (필드명, 파일명, bytes, content-type|None) -> (본문, content-type)"""
    b = uuid.uuid4().hex
    parts = [f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in fields.items() if v is not None]
    for name, filename, data, ctype in files:
        ct = ctype or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        safe = filename.replace('"', "_").replace("\r", "_").replace("\n", "_")
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{name}"; filename="{safe}"\r\n'
                     f"Content-Type: {ct}\r\n\r\n".encode() + data + b"\r\n")
    return b"".join(parts) + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"


def file_part(field: str, path: str) -> tuple:
    p = Path(path)
    return field, p.name, p.read_bytes(), None


def _mask(text: str, secrets: Iterable[str]) -> str:
    for s in (s for s in secrets if s):
        text = text.replace(s, "***")
    return text


def _retry_after(headers: Mapping[str, str]) -> Optional[float]:
    try:
        return float(headers["retry-after"])
    except (KeyError, ValueError):
        return None


def request(method: str, url: str, *, label: str, headers: Mapping[str, str] = {}, query: Mapping[str, Any] | None = None,
            json: Any = None, form: Mapping[str, Any] | None = None, data: bytes | None = None,
            files: Iterable[tuple] = (), ok: Iterable[int] = range(200, 300), timeout: float = 60,
            retries: int = 0, final: bool = False, secrets: Iterable[str] = (),
            sleep: Callable[[float], None] = time.sleep) -> Response:
    """본문은 json / form / files(+form) / data 중 하나."""
    if final and retries:
        raise ValueError("final 호출은 재시도할 수 없음")
    secrets, files, ok = tuple(secrets), tuple(files), tuple(ok)
    clean = {k: v for k, v in (form or {}).items() if v is not None}
    body, ctype = (multipart(clean, files) if files
                   else (jsonlib.dumps(json, ensure_ascii=False).encode(), "application/json") if json is not None
                   else (urllib.parse.urlencode(clean).encode(), "application/x-www-form-urlencoded") if form is not None
                   else (data, None))
    full = f"{url}{'&' if '?' in url else '?'}{urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})}" if query else url
    head = {"User-Agent": UA, **({"Content-Type": ctype} if ctype else {}), **headers}
    for attempt in range(retries + 1):
        try:
            r = transport(urllib.request.Request(full, data=body, method=method, headers=head), timeout)
        except (http.client.InvalidURL, ValueError):
            # 주소·헤더 형식 오류는 전송 전에 난다. 예외 문구에 토큰이 들어갈 수 있어 버린다
            raise ChannelError(f"{label}: 주소 또는 토큰에 허용되지 않는 문자가 있음 (공백, 줄바꿈 확인)") from None
        except (OSError, http.client.HTTPException) as e:
            reason = type(getattr(e, "reason", e)).__name__
            err: ChannelError = (AmbiguousPublish if final else ChannelError)(f"{label}: 네트워크 오류 ({reason})", transient=True)
        else:
            if r.status in ok:
                return r
            detail = _mask(r.body.decode(errors="replace")[:400], secrets)
            kind = AmbiguousPublish if final and r.status >= 500 else ChannelError
            err = kind(f"{label}: HTTP {r.status} {detail}", status=r.status,
                       transient=r.status in (408, 429) or r.status >= 500, retry_after=_retry_after(r.headers))
        if attempt == retries or not err.transient:
            raise err
        sleep(min(err.retry_after or 2 ** attempt, 60))
    raise AssertionError("unreachable")
