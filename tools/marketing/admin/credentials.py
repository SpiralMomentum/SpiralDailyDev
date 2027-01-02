"""토큰 관리: 저장, 지우기, 갱신, 로그인. 값은 쓰기만 하고 어떤 응답에도 담지 않는다.

- 채널이 선언한 키와 공용 키(SHARED_ENV)만 쓸 수 있다. 임의의 환경변수는 만들 수 없다
- 토큰을 보낼 서버 주소를 바꾸려면 그 토큰도 다시 넣어야 한다 (저장된 토큰이 다른 서버로 가지 않게)
- 바꿀 필요가 없는 API 주소와 버전은 화면에서 바꿀 수 없다 (.env 를 직접 고친다)
"""
from __future__ import annotations

import importlib
import os
import sys
import threading
from typing import Any, Mapping, Optional
from urllib.parse import urlsplit

from admin.errors import ApiFail
from common.envfile import parse_env
from hub import registry, store, tokens
from hub.commands import oauth
from hub.commands.posts import SHARED_ENV
from hub.contract import Channel, EnvKey
from hub.env import channel_env, save_env

MAX_VALUE = 4096
HOSTS: Mapping[str, str] = {   # 서버 주소 -> 그 서버로 가는 비밀값
    "MKT_BSKY_HOST": "MKT_BSKY_APP_PASSWORD", "MKT_MASTODON_BASE": "MKT_MASTODON_TOKEN",
    "MKT_STORAGE_ENDPOINT": "MKT_STORAGE_SECRET_KEY"}
SAFE_SUFFIXED = frozenset({"MKT_IG_MEDIA_HOST", "MKT_THREADS_MEDIA_HOST", "MKT_STORAGE_PUBLIC_BASE", "MKT_LINKEDIN_VERSION"})
FILE_ONLY_SUFFIX = ("_HOST", "_BASE", "_ENDPOINT", "_URL", "_VERSION")
DERIVED: Mapping[str, tuple] = {"MKT_LINKEDIN_TOKEN": ("MKT_LINKEDIN_AUTHOR_URN",)}   # 토큰의 계정에서 나온 값
SHARED = frozenset(k for _, keys in SHARED_ENV for k in keys)
SHARED_SECRET = frozenset({"SLACK_BOT_TOKEN", "MKT_STORAGE_ACCESS_KEY", "MKT_STORAGE_SECRET_KEY"})
_write = threading.Lock()   # 갱신 중에 새로 저장한 토큰을 옛 토큰의 갱신 결과가 덮지 않게 한다


# ---------------------------------------------------------------- 규칙 (순수 함수)

def file_only(name: str) -> bool:
    return name.endswith(FILE_ONLY_SUFFIX) and name not in HOSTS and name not in SAFE_SUFFIXED


def auto_saved(p: Any) -> frozenset:
    """로그인과 갱신이 채우는 값. refresh token(없으면 access token)만 직접 넣을 수 있다."""
    return frozenset(p.token_keys) - {p.refresh_key or p.access_key} if p else frozenset()


def value_error(name: str, v: Any) -> Optional[str]:
    """오류 문구에 값을 넣지 않는다."""
    if not isinstance(v, str) or not v:
        return f"{name}: 값이 비어 있음"
    if len(v) > MAX_VALUE:
        return f"{name}: 값이 너무 김 ({MAX_VALUE}자까지)"
    if not all("!" <= c <= "~" for c in v):
        return f"{name}: 공백, 줄바꿈, 한글이 섞여 있음. 값만 다시 복사하세요"
    if parse_env(f"{name}={v}") != {name: v}:
        return f"{name}: 앞뒤의 따옴표를 빼세요"
    if name in HOSTS and not _https(v):
        return f"{name}: https:// 로 시작하는 주소만 가능"
    return None


def _https(v: str) -> bool:
    try:
        u = urlsplit(v)
        return u.scheme == "https" and bool(u.hostname) and "@" not in u.netloc
    except ValueError:
        return False


def redirected(values: Mapping[str, str], clear: frozenset, now: Mapping[str, str], defaults: Mapping[str, str]) -> list:
    """이미 저장된 비밀값이 다른 서버로 가게 되는 주소 키."""
    def target(k: str) -> str:
        return values.get(k) or ("" if k in clear else now.get(k, "")) or defaults.get(k, "")
    return [k for k, secret in HOSTS.items() if (k in values or k in clear) and now.get(secret)
            and target(k).rstrip("/") != (now.get(k) or defaults.get(k, "")).rstrip("/")
            and secret not in values and secret not in clear]


def stale_after(values: Mapping[str, str], providers: list) -> frozenset:
    """토큰을 직접 바꾸면 함께 지울, 이전 토큰에 딸린 값."""
    linked = (k for p in providers if p.token_keys and {p.refresh_key or p.access_key} & set(values)
              for k in (*p.token_keys, p.marker_key) if k)
    derived = (d for k in values for d in DERIVED.get(k, ()))
    return frozenset({*linked, *derived}) - set(values)


# ---------------------------------------------------------------- 조회

def provider(channel_id: str) -> Any:
    return importlib.import_module(f"channels.{channel_id}").LOGIN if channel_id in oauth.PROVIDERS else None


def _file_values(ctx: Any) -> dict:
    return parse_env(ctx.env_path.read_text(encoding="utf-8")) if ctx.env_path.exists() else {}


def env_row(k: EnvKey, env: Mapping[str, str], auto: frozenset = frozenset()) -> dict:
    outside = bool(os.environ.get(k.name))
    return {"name": k.name, "help": k.help, "required": k.required, "secret": k.secret, "set": bool(env.get(k.name)),
            "has_default": bool(k.default), "outside": outside, "shared": k.name in SHARED, "auto": k.name in auto,
            "editable": not (outside or file_only(k.name) or k.name in auto)}


def channel_extra(ctx: Any, ch: Channel, env: Mapping[str, str]) -> dict:
    p = provider(ch.id)
    if not p:
        return {"env": [env_row(k, env) for k in ch.env], "can_refresh": bool(ch.refresh), "login": None}
    need = (p.client_id_key, p.client_secret_key if p.secret_required else "")
    role = {p.client_id_key: "app", p.client_secret_key: "app", p.refresh_key or p.access_key: "issued"}   # 로그인 전에 넣을 값 / 로그인이 채우는 값
    return {"env": [{**env_row(k, env, auto_saved(p)), "role": role.get(k.name)} for k in ch.env], "can_refresh": bool(ch.refresh),
            "login": {"needs": [k for k in need if k and not env.get(k)], "running": ch.id in ctx.logins.running(),
                      "error": ctx.logins.error(ch.id), "result": ctx.logins.result(ch.id)}}


def shared_view(env: Mapping[str, str]) -> list:
    return [{"title": title, "env": [env_row(EnvKey(k, "", False, k in SHARED_SECRET), env) for k in keys]}
            for title, keys in SHARED_ENV]


def file_view(ctx: Any) -> dict:
    """다른 사용자가 읽을 수 있는 권한이면 화면에서 알린다."""
    try:
        return {"exists": True, "private": not ctx.env_path.stat().st_mode & 0o077}
    except OSError:
        return {"exists": False, "private": True}


# ---------------------------------------------------------------- 변경

def _write_env(ctx: Any, values: Mapping[str, str], clear: frozenset, what: str) -> None:
    present = _file_values(ctx)
    gone = {k: "" for k in clear if present.get(k)}
    try:
        save_env({**values, **gone}, ctx.env_path)
    except (OSError, ValueError) as e:
        raise ApiFail(500, f".env 에 저장하지 못함 ({type(e).__name__})") from None
    print(f"[admin] {what}: {', '.join(sorted({**values, **gone})) or '없음'}", file=sys.stderr)


def _refuse_outside(names: Any) -> None:
    outside = sorted(k for k in names if os.environ.get(k))
    if outside:
        raise ApiFail(409, f"실행 환경변수로 들어온 값이라 여기서 바꿀 수 없음: {', '.join(outside)}")


def save(ctx: Any, body: Mapping) -> dict:
    """{values: {키: 값}, clear: [키]}. 하나라도 잘못되면 아무것도 저장하지 않는다."""
    values, clear = body.get("values", {}), body.get("clear", [])
    if (set(body) - {"values", "clear"} or not isinstance(values, dict) or not isinstance(clear, list)
            or not all(isinstance(k, str) for k in clear) or not (values or clear) or set(values) & set(clear)):
        raise ApiFail(400, "저장 요청이 올바르지 않음")
    chs = registry.all_channels()
    providers = [p for p in map(provider, chs) if p]
    auto = frozenset().union(*map(auto_saved, providers))
    declared = {k.name for c in chs.values() for k in c.env} | SHARED
    names = {*values, *clear}
    if any(k not in declared or file_only(k) or k in auto for k in names):
        raise ApiFail(400, "이 화면에서 바꿀 수 없는 키가 있음")
    _refuse_outside(names)
    values = {k: v.strip() if isinstance(v, str) else v for k, v in values.items()}
    errors = [e for k, v in values.items() if (e := value_error(k, v))]
    if errors:
        raise ApiFail(400, ". ".join(errors))
    defaults = {k.name: k.default for c in chs.values() for k in c.env}
    with _write:
        moved = redirected(values, frozenset(clear), ctx.read_env(), defaults)
        if moved:
            raise ApiFail(409, "서버 주소를 바꾸려면 그 서버의 토큰도 함께 넣으세요: " + ", ".join(HOSTS[k] for k in moved))
        _write_env(ctx, values, frozenset(clear) | stale_after(values, providers), "토큰 설정 변경")
    return {"ok": True, "saved": sorted(values), "cleared": sorted(clear)}


def disconnect(ctx: Any, ch: Channel) -> dict:
    """이 채널만 쓰는 값을 모두 지운다. 다른 채널과 함께 쓰는 값은 남긴다."""
    others = {k.name for c in registry.all_channels().values() if c.id != ch.id for k in c.env} | SHARED
    p = provider(ch.id)
    own = frozenset({k.name for k in ch.env} - others | ({p.marker_key} - {""} if p else set()))
    _refuse_outside(own)
    if ch.id in ctx.logins.running():
        raise ApiFail(409, "로그인이 진행 중임")
    with _write:
        _write_env(ctx, {}, own, f"{ch.id} 연결 해제")
    return {"ok": True}


def refresh(ctx: Any, ch: Channel) -> dict:
    try:
        with _write:
            rows = tokens.refresh(ch.id)
    except store.StoreError as e:
        raise ApiFail(409, str(e)) from None
    row = rows[0]
    if not row["ok"]:
        raise ApiFail(502, ("새 토큰을 저장하지 못함. 이전 토큰이 무효일 수 있으니 다시 발급하세요. " if row.get("lost") else "") + row["error"])
    return {"ok": True, "saved": row["saved"]}


def login(ctx: Any, ch: Channel) -> dict:
    """공급자 화면을 이 컴퓨터의 브라우저로 연다. state, PKCE, 루프백 콜백은 hub login 과 같은 코드다."""
    p = provider(ch.id)
    if not p:
        raise ApiFail(400, f"{ch.label}: 로그인으로 발급하는 채널이 아님")
    if ctx.demo:
        raise ApiFail(400, "데모에서는 로그인하지 않음")
    if ctx.logins.running():
        raise ApiFail(409, "다른 로그인이 진행 중임. 끝나거나 5분이 지난 뒤 다시 시도하세요")
    _refuse_outside(p.token_keys)
    env = channel_env(ch, ctx.read_env())
    err = ctx.logins.start(ch.id, lambda: oauth.login(p, env))
    if err:
        raise ApiFail(409, err)
    return {"ok": True, "started": True}


ACTIONS = {"refresh": refresh, "login": login, "disconnect": disconnect}


def act(ctx: Any, action: str, channel_id: str) -> dict:
    ch = registry.all_channels().get(channel_id)
    if not ch or ch.manual:
        raise ApiFail(404, "없는 채널")
    return ACTIONS[action](ctx, ch)
