"""OAuth 채널 공통: 인증 URL, 토큰 교환, 회전하는 refresh token 의 안전한 갱신·저장.

refresh token 이 1회용인 공급자(X)는 새 값을 잃으면 사람이 다시 로그인해야 한다. 그래서
- 갱신은 rotate() 한 곳에서만, 채널별 파일 잠금 안에서 하고, 응답을 받으면 쓰기 전에 .env 에 먼저 저장한다.
- 프로세스 환경변수가 .env 보다 우선하므로, 환경변수 값에서 갱신했으면 그 값의 지문을 .env 에 남긴다.
  이후 같은 환경변수를 보면 .env 쪽이 더 새 값임을 알 수 있다 (latest()).
- CI 에서는 게시 도중 갱신하지 않는다. 실행 환경이 사라지면 새 값도 사라지므로, 호출자가 refresh() 로 먼저 갱신하고
  secret 에 저장해야 한다.
"""
from __future__ import annotations

import base64
import contextlib
import fcntl
import hashlib
import os
import secrets
import urllib.parse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Optional

from common.envfile import ENV_FILE
from hub import rest
from hub.contract import AmbiguousPublish, ChannelError, Env, TokenInfo
from hub.env import read_env, save_env
from hub.store import state_dir

PORT = 8765
MARGIN = timedelta(minutes=10)


@dataclass(frozen=True)
class Provider:
    id: str
    auth_url: str
    token_url: Callable[[Env], str]
    scope: str
    redirect_host: str                 # 공급자 문서가 허용하는 루프백 표기
    client_id_key: str
    client_secret_key: str
    secret_required: bool = True
    basic_auth: bool = False           # True: client 인증을 Authorization: Basic 으로
    pkce: bool = False
    auth_params: Mapping[str, str] = ()          # type: ignore[assignment]
    code_params: Mapping[str, str] = ()          # type: ignore[assignment]
    access_key: str = ""
    refresh_key: str = ""
    expires_key: str = ""
    refresh_expires_key: str = ""
    marker_key: str = ""               # 환경변수에서 시작한 갱신의 지문. 회전 공급자만
    after: Optional[Callable[[Env], tuple]] = None   # 로그인 직후 조회 -> (저장할 값, 화면에 보일 정보)

    @property
    def token_keys(self) -> tuple:
        return tuple(k for k in (self.access_key, self.refresh_key, self.expires_key, self.refresh_expires_key) if k)


# ---------------------------------------------------------------- 순수 함수

def redirect_uri(p: Provider, port: int = PORT) -> str:
    return f"http://{p.redirect_host}:{port}/callback"


def challenge(verifier: str) -> str:
    """PKCE S256 (RFC 7636)."""
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def authorize_url(p: Provider, client_id: str, redirect: str, state: str, verifier: str) -> str:
    q = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect, "scope": p.scope, "state": state,
         **({"code_challenge": challenge(verifier), "code_challenge_method": "S256"} if p.pkce else {}),
         **dict(p.auth_params)}
    return f"{p.auth_url}?{urllib.parse.urlencode(q, quote_via=urllib.parse.quote)}"


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:32]


def iso_after(seconds: Any, now: datetime) -> str:
    return (now + timedelta(seconds=int(seconds))).isoformat(timespec="seconds")


def parse_expiry(value: str | None) -> Optional[datetime]:
    """ISO 8601 또는 epoch 초. 해석할 수 없으면 None."""
    try:
        t = (datetime.fromtimestamp(int(value), timezone.utc) if str(value).isdigit()
             else datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except (ValueError, OverflowError, OSError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def token_values(p: Provider, data: Mapping[str, Any], now: datetime) -> dict:
    """토큰 응답 -> {환경변수: 값}. 응답에 없는 값은 넣지 않는다 (기존 값 유지)."""
    pairs = ((p.access_key, data.get("access_token")), (p.refresh_key, data.get("refresh_token")),
             (p.expires_key, data.get("expires_in") and iso_after(data["expires_in"], now)),
             (p.refresh_expires_key, data.get("refresh_token_expires_in")
              and iso_after(data["refresh_token_expires_in"], now)))
    return {k: str(v) for k, v in pairs if k and v}


def usable(p: Provider, env: Env, now: datetime) -> bool:
    t = parse_expiry(env.get(p.expires_key))
    return bool(env.get(p.access_key)) and t is not None and t - now > MARGIN


# ---------------------------------------------------------------- 네트워크

def token_request(p: Provider, env: Env, form: Mapping[str, str]) -> dict:
    """토큰 엔드포인트 호출. 재시도하지 않는다 (code 와 1회용 refresh token 은 두 번 쓸 수 없다)."""
    cid, secret = env.get(p.client_id_key, ""), env.get(p.client_secret_key, "")
    if not cid or (p.secret_required and not secret):
        raise ChannelError(f"{p.id}: {p.client_id_key}{' / ' + p.client_secret_key if p.secret_required else ''} 설정 누락")
    basic = base64.b64encode(f"{cid}:{secret}".encode()).decode()
    use_basic = p.basic_auth and bool(secret)
    body = {**form, **({} if use_basic else {"client_id": cid, **({"client_secret": secret} if secret else {})})}
    hide = [secret, basic, *(form.get(k, "") for k in ("code", "refresh_token", "code_verifier"))]
    try:
        r = rest.request("POST", p.token_url(env), label=f"{p.id} 토큰", form=body, secrets=hide, timeout=30,
                         headers={"Authorization": f"Basic {basic}"} if use_basic else {})
    except ChannelError as e:
        hint = f". `hub login {p.id}` 로 다시 로그인하세요" if e.status in (400, 401) else ""
        raise ChannelError(f"{e}{hint}", status=e.status, transient=e.transient, retry_after=e.retry_after) from None
    try:
        data = r.json()
    except ValueError:
        data = None
    if not isinstance(data, dict) or not data.get("access_token"):
        raise ChannelError(f"{p.id} 토큰: 응답에 access_token 이 없음")
    return data


# ---------------------------------------------------------------- 저장과 갱신

def env_file() -> Path:
    return Path(os.environ.get("MKT_ENV_FILE") or ENV_FILE)


def latest(p: Provider, env: Env) -> dict:
    """env 에 .env 의 더 새로운 토큰을 반영한다 (다른 프로세스가 그 사이 갱신했을 수 있다)."""
    saved, override = read_env(env_file(), {}), os.environ.get(p.refresh_key)
    if override and saved.get(p.marker_key) != fingerprint(override):
        # 환경변수로 새 토큰을 넣은 경우: .env 의 access token 은 다른 로그인의 것일 수 있다
        return {**env, **{k: os.environ.get(k, "") for k in p.token_keys}}
    return {**env, **{k: saved[k] for k in p.token_keys if saved.get(k)}}


def store_tokens(p: Provider, values: Mapping[str, str]) -> None:
    override = os.environ.get(p.refresh_key) if p.marker_key else None
    save_env({**values, **({p.marker_key: fingerprint(override)} if override else {})}, env_file())


@contextlib.contextmanager
def _locked(p: Provider) -> Iterator[None]:
    """갱신 전용 잠금. store.locked() 와 별개다 (네트워크 호출 동안 잡고 있다)."""
    d = state_dir()
    d.mkdir(parents=True, exist_ok=True)
    with (d / f".oauth-{p.id}.lock").open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def _rotate(p: Provider, env: Env) -> dict:
    """잠금 안에서만 호출. 새 토큰을 저장한 뒤에야 돌려준다."""
    if not env.get(p.refresh_key):
        raise ChannelError(f"{p.id}: {p.refresh_key} 없음. `hub login {p.id}` 로 로그인하세요")
    if not os.access(env_file().parent, os.W_OK):
        raise ChannelError(f"{p.id}: 새 토큰을 저장할 수 없어 갱신하지 않음 (쓰기 권한 확인)")
    data = token_request(p, env, {"grant_type": "refresh_token", "refresh_token": env[p.refresh_key]})
    values = {p.refresh_key: env[p.refresh_key], **token_values(p, data, datetime.now(timezone.utc))}
    try:
        store_tokens(p, values)
    except OSError as e:
        raise ChannelError(f"{p.id}: 갱신한 토큰 저장 실패 ({type(e).__name__}). `hub login {p.id}` 가 필요할 수 있음") from None
    return values


def refresh(p: Provider, env: Env) -> dict:
    """강제 갱신. 1회용 토큰을 잃지 않도록 여기서도 .env 에 저장하고, 호출자(CI secret 등)를 위해 새 값을 돌려준다."""
    with _locked(p):
        return _rotate(p, latest(p, env))


def access_token(p: Provider, env: Env) -> str:
    """유효한 access token. 만료가 가까울 때만 갱신한다."""
    cur = latest(p, env)
    if usable(p, cur, datetime.now(timezone.utc)):
        return cur[p.access_key]
    if not (cur.get(p.refresh_key) and cur.get(p.client_id_key)):
        if cur.get(p.access_key):
            return cur[p.access_key]   # 만료 시각을 모르고 갱신 수단도 없음: 그대로 시도한다
        raise ChannelError(f"{p.id}: 토큰 없음. `hub login {p.id}` 로 로그인하세요")
    with _locked(p):
        cur = latest(p, env)
        if usable(p, cur, datetime.now(timezone.utc)):
            return cur[p.access_key]
        if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
            raise ChannelError(f"{p.id}: access token 만료. CI 에서는 게시 전에 토큰을 갱신하고 secret 에 저장해야 함")
        return _rotate(p, cur)[p.access_key]


def rotating_token_info(p: Provider, env: Env, note: str) -> TokenInfo:
    """만료 시각을 모르면 지금 만료된 것으로 본다 (자동 갱신 대상에 들어가게)."""
    t = parse_expiry(latest(p, env).get(p.expires_key))
    at = (t or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
    return TokenInfo(at, note if t else f"access token 이 없거나 만료 시각을 몰라 갱신이 필요함. {note}", refreshable=True)


def new_state() -> str:
    return secrets.token_urlsafe(32)


def new_verifier() -> str:
    return secrets.token_urlsafe(64)


def created(r: rest.Response, label: str, pick: Callable[[Any], Any]) -> str:
    """최종 게시 응답에서 ID 를 꺼낸다. 2xx 인데 ID 가 없으면 게시 여부를 사람이 확인해야 한다."""
    try:
        value = pick(r.json())
    except (ValueError, KeyError, TypeError, AttributeError):
        value = None
    if not value:
        raise AmbiguousPublish(f"{label}: 성공 응답이지만 게시물 ID 가 없음", status=r.status)
    return str(value)
