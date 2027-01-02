"""`hub login <채널>`: 브라우저 로그인 -> 루프백 콜백 -> 코드 교환 -> .env 저장. 토큰은 출력하지 않는다."""
from __future__ import annotations

import hmac
import importlib
import os
import socketserver
import sys
import time
import urllib.parse
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
from typing import Any, Callable, Mapping

from channels import _oauth
from hub.commands import Command
from hub.contract import ChannelError
from hub.env import channel_env, read_env
from hub.registry import get_channel

PROVIDERS = ("youtube", "x", "linkedin", "pinterest")
TIMEOUT = 300
PAGE = "<!doctype html><meta charset=utf-8><title>마케팅 허브</title><p>{}</p>"


def parse_callback(target: str, state: str) -> tuple:
    """요청 경로 -> (종류, 값). 종류: code | denied | ignore (순수 함수).

    state 가 맞지 않는 요청은 무시하고 계속 기다린다 (다른 페이지가 로그인을 방해하거나 코드를 끼워 넣지 못하게).
    """
    u = urllib.parse.urlsplit(target)
    q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
    if u.path != "/callback" or not hmac.compare_digest(q.get("state", "").encode(), state.encode()):
        return "ignore", ""
    return ("code", q["code"]) if q.get("code") else ("denied", q.get("error", "code 없음")[:80])


class CallbackServer(socketserver.TCPServer):
    allow_reuse_address = True

    def __init__(self, port: int, state: str):
        self.state, self.result = state, ("ignore", "")
        super().__init__(("127.0.0.1", port), _Handler)   # 루프백에만 바인드


class _Handler(BaseHTTPRequestHandler):
    timeout = 5   # 아무것도 보내지 않는 연결이 로그인을 막지 않게

    def do_GET(self) -> None:
        kind, value = parse_callback(self.path, self.server.state)
        if kind != "ignore":
            self.server.result = (kind, value)
        code, text = {"code": (200, "로그인을 받았습니다. 이 탭을 닫고 터미널이나 어드민에서 결과를 확인하세요."),
                      "denied": (400, "로그인이 취소되었습니다."), "ignore": (404, "잘못된 요청입니다.")}[kind]
        data = PAGE.format(text).encode()
        self.send_response(code)
        for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(data))),
                     ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a: Any) -> None:
        """기본 로그는 code 가 들어 있는 URL 을 찍으므로 끈다."""


def wait_for_code(server: CallbackServer, timeout: float, clock: Callable[[], float] = time.monotonic) -> str:
    end = clock() + timeout
    while server.result[0] == "ignore" and clock() < end:
        server.timeout = max(min(end - clock(), 1), 0.01)
        server.handle_request()
    kind, value = server.result
    if kind == "code":
        return value
    raise ChannelError(f"로그인 거부됨: {value}" if kind == "denied" else f"로그인 시간 초과 ({timeout:.0f}초)")


def login(p: _oauth.Provider, env: Mapping[str, str], *, port: int = _oauth.PORT, timeout: float = TIMEOUT,
          open_url: Callable[[str], Any] = webbrowser.open, log: Callable[[str], None] = lambda s: print(s, file=sys.stderr)) -> dict:
    need = [k for k in (p.client_id_key, p.client_secret_key if p.secret_required else "") if k and not env.get(k)]
    if need:
        raise ValueError(f"먼저 .env 에 {', '.join(need)} 를 넣으세요")
    state, verifier, redirect = _oauth.new_state(), _oauth.new_verifier(), _oauth.redirect_uri(p, port)
    url = _oauth.authorize_url(p, env[p.client_id_key], redirect, state, verifier)
    try:
        server = CallbackServer(port, state)
    except OSError:
        raise ChannelError(f"포트 {port} 를 열 수 없음. 쓰고 있는 프로그램을 끄거나 --port 로 바꾸고 그 주소를 공급자에 등록하세요") from None
    with server:
        log(f"콜백 주소: {redirect}\n브라우저가 열리지 않으면 이 컴퓨터의 브라우저에서 여세요:\n{url}")
        try:
            open_url(url)
        except Exception:  # noqa: BLE001 - 브라우저가 없어도 URL 로 진행할 수 있다
            log("브라우저를 열지 못함")
        code = wait_for_code(server, timeout)
    data = _oauth.token_request(p, env, {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect,
                                         **({"code_verifier": verifier} if p.pkce else {}), **dict(p.code_params)})
    if p.refresh_key and not data.get("refresh_token"):
        raise ChannelError(f"{p.id}: refresh token 을 받지 못함. 공급자의 앱 권한 설정을 확인하고 다시 로그인하세요")
    values = _oauth.token_values(p, data, datetime.now(timezone.utc))
    _oauth.store_tokens(p, values)   # 뒤따르는 조회가 실패해도 토큰은 남긴다
    extra, info = _after(p, {**env, **values})
    if extra:
        _oauth.store_tokens(p, extra)
    saved = {**values, **extra}
    # 회전 공급자는 지문으로 .env 쪽이 새 값임을 알 수 있다. 나머지는 환경변수가 계속 이기므로 알려준다
    shadowed = [] if p.marker_key else [k for k, v in saved.items() if os.environ.get(k, v) != v]
    return {"channel": p.id, "saved": sorted(saved), "expires_at": values.get(p.expires_key), **info,
            **({"warning": f"환경변수가 .env 보다 우선함. 해제하거나 바꾸세요: {', '.join(shadowed)}"} if shadowed else {})}


def _after(p: _oauth.Provider, env: Mapping[str, str]) -> tuple:
    if not p.after:
        return {}, {}
    try:
        return p.after(env)
    except ChannelError as e:
        return {}, {"note": f"토큰은 저장했지만 계정 조회 실패: {e}"}


def run_login(a: Any) -> tuple:
    p = importlib.import_module(f"channels.{a.channel}").LOGIN
    return login(p, channel_env(get_channel(a.channel), read_env()), port=a.port, timeout=a.timeout), 0


def run_x_posts(a: Any) -> tuple:
    x = importlib.import_module("channels.x")
    env = channel_env(x.CHANNEL, read_env())
    return (x.get_post(env, a.id) if a.id else x.list_posts(env, a.limit)), 0


COMMANDS = (
    Command("login", "브라우저 로그인으로 토큰 발급·저장", run_login,
            ((("channel",), {"choices": PROVIDERS}), (("--port",), {"type": int, "default": _oauth.PORT}),
             (("--timeout",), {"type": float, "default": TIMEOUT}))),
    Command("x-posts", "X 에 실제로 올라간 게시물 조회 (유료 읽기)", run_x_posts,
            ((("--id",), {"default": None}), (("--limit",), {"type": int, "default": 10}))),
)
