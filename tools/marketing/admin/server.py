"""로컬 전용 HTTP 서버. 보안 검사, 정적 파일, 미디어(Range), JSON 라우팅만 한다.

- 127.0.0.1 에만 바인드하고 Host 를 허용 목록과 비교한다 (DNS 리바인딩 방지)
- /api/ 는 모두 실행마다 새로 만드는 접속 키를 헤더로 요구한다. 키는 시작할 때 터미널과 브라우저에만 알려주고 응답에 담지 않는다.
  쿠키가 아니라 헤더라서 다른 사이트(CSRF)나 이 컴퓨터의 다른 프로그램이 요청을 만들 수 없다
- 변경 요청은 Origin 과 application/json 도 확인한다
- 미디어는 홍보물에 등록된 state/media 파일만 준다
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import socketserver
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Mapping, Optional
from urllib.parse import parse_qs, urlsplit

from admin import api, credentials
from admin.api import ApiFail, Ctx
from hub import store

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC: Mapping[str, tuple] = {  # 경로 -> (파일, 형식). 목록에 없는 파일은 주지 않는다
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/previews.js": ("previews.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
}
MEDIA_TYPES: Mapping[str, str] = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif",
    "mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/quicktime", "webm": "video/webm"}
MEDIA_RE = re.compile(r"/(media/[0-9a-f]{64}\.([a-z0-9]{1,5}))")
POST_RE = re.compile(r"/api/posts/([a-z0-9][a-z0-9_-]{0,119})/([a-z_]+)")
CHANNEL_RE = re.compile(r"/api/channels/([a-z0-9_]{1,40})/([a-z]+)")
MAX_BODY = 512 * 1024
CHUNK = 256 * 1024


def csp(demo: bool) -> str:
    """데모는 외부 이미지도 막는다."""
    media = "'self'" if demo else "'self' https:"
    return ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
            f"img-src {media}; media-src {media}; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def parse_range(header: Optional[str], size: int) -> Optional[tuple]:
    """단일 구간만 지원. None = 전체, 범위 밖이면 ValueError (순수 함수)."""
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", (header or "").strip(), re.ASCII)
    if not m or m.groups() == ("", ""):
        return None
    a, b = m.groups()
    if a and b and int(b) < int(a):
        return None
    start, end = (int(a), min(int(b), size - 1) if b else size - 1) if a else (max(size - int(b), 0), size - 1)
    if start >= size or start > end:
        raise ValueError("range")
    return start, end


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, ctx: Ctx, port: int):
        self.ctx, self.key = ctx, secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", port), Handler)
        self.hosts = frozenset({f"127.0.0.1:{self.server_port}", f"localhost:{self.server_port}"})

    def server_bind(self) -> None:
        # HTTPServer.server_bind 는 역방향 DNS 를 조회하므로 건너뛴다
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "mkt-admin", ""
    timeout = 60
    server: Server

    def log_message(self, fmt: str, *args: Any) -> None:
        pass

    # ---- 응답

    def head(self, status: int, ctype: str, length: int, extra: Mapping[str, str] = {}) -> None:
        self.send_response(status)
        for k, v in {"Content-Type": ctype, "Content-Length": str(length), "Cache-Control": "no-store",
                     "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                     "Cross-Origin-Resource-Policy": "same-origin", "Cross-Origin-Opener-Policy": "same-origin",
                     "Content-Security-Policy": csp(self.server.ctx.demo), **extra}.items():
            self.send_header(k, v)
        self.end_headers()

    def write(self, data: bytes) -> None:
        if self.command != "HEAD":
            self.wfile.write(data)

    def reply(self, status: int, obj: Any) -> None:
        data = api.dump(obj, api.secrets_of(self.server.ctx.read_env()))
        # 오류 때는 읽지 않은 본문이 남아 있을 수 있으므로 연결을 닫는다
        self.head(status, "application/json; charset=utf-8", len(data), {"Connection": "close"} if status >= 400 else {})
        self.write(data)

    def guarded(self, fn: Any) -> None:
        try:
            self.check_host()
            fn()
        except ApiFail as e:
            self.reply(e.status, {"error": str(e)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception as e:  # noqa: BLE001 - 내부 정보는 터미널에만
            print(f"[admin] {self.command} 처리 오류: {type(e).__name__}", file=sys.stderr)
            self.reply(500, {"error": f"서버 오류 ({type(e).__name__})"})

    # ---- 검사

    def check_host(self) -> None:
        if (self.headers.get_all("Host") or [None]) not in [[h] for h in self.server.hosts]:
            raise ApiFail(421, "허용되지 않은 Host")
        if self.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin") and urlsplit(self.path).path != "/":
            raise ApiFail(403, "다른 사이트에서 온 요청")

    def check_key(self) -> None:
        if not hmac.compare_digest((self.headers.get("X-Admin-Key") or "").encode(), self.server.key.encode()):
            raise ApiFail(401, "접속 키가 없거나 맞지 않음. 어드민을 실행한 터미널에 나온 주소로 다시 여세요")

    def check_write(self) -> None:
        if self.headers.get("Origin") != f"http://{self.headers['Host']}":
            raise ApiFail(403, "허용되지 않은 Origin")
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            raise ApiFail(415, "application/json 만 받음")

    def read_json(self) -> dict:
        n = self.headers.get("Content-Length") or ""
        if self.headers.get("Transfer-Encoding") or not (n.isascii() and n.isdigit()):
            raise ApiFail(411, "Content-Length 필요")
        if int(n) > MAX_BODY:
            raise ApiFail(413, "요청이 너무 큼")
        try:
            body = json.loads(self.rfile.read(int(n)))
        except (ValueError, RecursionError):
            raise ApiFail(400, "JSON 이 아님") from None
        if not isinstance(body, dict):
            raise ApiFail(400, "JSON 객체가 아님")
        return body

    # ---- 라우팅

    def do_GET(self) -> None:
        self.guarded(self.get)

    do_HEAD = do_GET

    def do_POST(self) -> None:
        self.guarded(self.post)

    def get(self) -> None:
        u = urlsplit(self.path)
        if u.path in STATIC:
            name, ctype = STATIC[u.path]
            data = (STATIC_DIR / name).read_bytes()
            self.head(200, ctype, len(data))
            self.write(data)
        elif u.path == "/api/state":
            self.check_key()
            self.get_state(parse_qs(u.query).get("rev", [""])[0])
        elif m := MEDIA_RE.fullmatch(u.path):
            self.get_media(m.group(1), m.group(2))
        else:
            raise ApiFail(404, "없는 경로")

    def get_state(self, rev: str) -> None:
        s = api.state(self.server.ctx)
        now = hashlib.sha256(json.dumps(s, sort_keys=True, default=str).encode()).hexdigest()[:16]
        self.reply(200, {"rev": now, **({"unchanged": True} if rev == now else s)})

    def get_media(self, rel: str, ext: str) -> None:
        root = (store.state_dir() / "media").resolve()
        path = (store.state_dir() / rel).resolve()
        if ext not in MEDIA_TYPES or rel not in api.registered_media() or path.parent != root or not path.is_file():
            raise ApiFail(404, "등록된 미디어가 아님")
        with path.open("rb") as f:
            size = path.stat().st_size
            try:
                part = parse_range(self.headers.get("Range"), size)
            except ValueError:
                self.head(416, MEDIA_TYPES[ext], 0, {"Content-Range": f"bytes */{size}"})
                return
            start, end = part or (0, size - 1)
            self.head(206 if part else 200, MEDIA_TYPES[ext], end - start + 1,
                      {"Accept-Ranges": "bytes", **({"Content-Range": f"bytes {start}-{end}/{size}"} if part else {})})
            if self.command == "HEAD":
                return
            f.seek(start)
            left = end - start + 1
            try:
                while left and (data := f.read(min(CHUNK, left))):
                    self.wfile.write(data)
                    left -= len(data)
            except OSError:  # 브라우저가 영상 요청을 중간에 끊는 것은 정상
                left = -1
            if left:
                self.close_connection = True

    def post(self) -> None:
        self.check_key()
        self.check_write()
        body, path, ctx = self.read_json(), urlsplit(self.path).path, self.server.ctx
        if path == "/api/bulk":
            self.reply(200, api.bulk(ctx, body))
        elif path == "/api/env":
            self.reply(200, credentials.save(ctx, body))
        elif m := POST_RE.fullmatch(path):
            self.reply(200, api.act(ctx, m.group(2), m.group(1), body))
        elif (m := CHANNEL_RE.fullmatch(path)) and m.group(2) in credentials.ACTIONS:
            self.reply(200, credentials.act(ctx, m.group(2), m.group(1)))
        elif m:
            self.reply(200, api.channel_act(ctx, m.group(2), m.group(1)))
        else:
            raise ApiFail(404, "없는 경로")


def make_server(ctx: Ctx, port: int) -> Server:
    return Server(ctx, port)
