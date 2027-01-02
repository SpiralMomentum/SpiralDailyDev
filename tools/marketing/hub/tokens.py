"""토큰 만료 현황과 갱신. 토큰 값은 출력하지 않는다.

CI(GITHUB_ACTIONS=true)에서는 MKT_GH_SECRETS_PAT 로 `gh secret set` 에 저장한다 (값은 stdin).
MKT_GH_ENVIRONMENT 가 있으면 그 Environment 의 secret 으로 저장한다. 저장소 secret 은 실행이 큐에 들어갈 때,
Environment secret 은 작업이 시작될 때 읽히므로 회전 토큰은 Environment 쪽이 안전하다.
확인한 문서 (2027-01-01): https://cli.github.com/manual/gh_secret_set ,
https://docs.github.com/en/actions/reference/security/secrets
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Mapping, Optional

from common.envfile import ENV_FILE
from hub import slack, store
from hub.contract import Channel, TokenInfo, missing_env
from hub.env import channel_env, read_env, save_env
from hub.registry import all_channels, get_channel

Env = Mapping[str, str]
DUE_DAYS = 7.0
MIN_GAP = timedelta(hours=1)   # 수명이 짧은 토큰(수 시간)을 15분마다 회전시키지 않는다


class SaveError(RuntimeError):
    """새 토큰을 저장하지 못함."""


def log(msg: str) -> None:
    print(f"[tokens] {msg}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------- 순수 함수

def days_left(expires_at: Optional[str], now: datetime) -> Optional[float]:
    return round((store.parse_time(expires_at) - now).total_seconds() / 86400, 2) if expires_at else None


def is_due(row: Mapping[str, Any], due_days: float) -> bool:
    return row["days_left"] is not None and row["days_left"] <= due_days


def needs_refresh(row: Mapping[str, Any], due_days: float, at: Optional[str], now: datetime) -> bool:
    """만료가 가깝거나, 채널이 갱신 가능하다고 했는데 만료 시각을 모를 때. at: 마지막 갱신 시각.

    방금 갱신했으면 건너뛰되, 곧 끊길 토큰은 간격과 무관하게 갱신한다.
    """
    left = row["days_left"]
    return row["configured"] and not row["error"] and row["refreshable"] and (left is None or is_due(row, due_days)) and (
        (left is not None and left < 0.02) or not at or now - store.parse_time(at) >= MIN_GAP)


def auto_ok(row: Mapping[str, Any], times: Mapping[str, str], now: datetime) -> bool:
    """최근 하루 안에 자동 갱신됐고 아직 유효하면 알리지 않는다 (수명이 몇 시간인 토큰의 반복 알림 방지)."""
    at = times.get(row["channel"])
    return bool(at) and row["days_left"] > 0 and now - store.parse_time(at) < timedelta(days=1)


# ---------------------------------------------------------------- 조회

def status(ch: Channel, env: Env, now: datetime) -> dict:
    cfg = channel_env(ch, env)
    missing = missing_env(ch, cfg)
    row = {"channel": ch.id, "label": ch.label, "configured": not missing, "missing": missing,
           "expires_at": None, "days_left": None, "note": "", "refreshable": ch.refresh is not None, "error": None}
    if missing or not ch.token_info:
        return {**row, "note": "설정 안 됨" if missing else "만료 정보를 제공하지 않는 채널"}
    try:
        info: TokenInfo = ch.token_info(cfg)
        return {**row, "expires_at": info.expires_at, "days_left": days_left(info.expires_at, now), "note": info.note,
                "refreshable": row["refreshable"] and info.refreshable}
    except Exception as e:  # noqa: BLE001 - 한 채널의 오류가 전체 현황을 막지 않게 한다
        return {**row, "error": slack.mask(f"{type(e).__name__}: {e}", env)}


def statuses(env: Env, now: Optional[datetime] = None) -> list:
    t = now or datetime.now(timezone.utc)
    return [status(c, env, t) for c in all_channels().values() if not c.manual]


def alert_expiring(env: Env, now: Optional[datetime] = None) -> list:
    """만료 7일 이내 토큰과 조회 오류를 하루 한 번 알린다."""
    t = now or datetime.now(timezone.utc)
    day = t.date().isoformat()
    if not slack.configured(env) or f"token-check:{day}" in slack.load_state()["alerts"]:
        return []
    times = refreshed_times()
    rows = [r for r in statuses(env, t) if r["error"] or (is_due(r, DUE_DAYS) and not auto_ok(r, times, t))]
    lines = [f"{r['label']}: " + (f"토큰 조회 실패 ({r['error']})" if r["error"] else
             f"{r['expires_at']} 만료 ({r['days_left']}일 남음), "
             + ("hub refresh 필요" if r["refreshable"] else "직접 재발급 필요")) for r in rows]
    if not lines or slack.notify(env, "토큰 확인 필요\n" + "\n".join(lines)):
        slack.update_state(lambda s: {**s, "alerts": {**s["alerts"], f"token-check:{day}": store.now_iso()}})
    return [r["channel"] for r in rows]


# ---------------------------------------------------------------- 저장

def in_ci() -> bool:
    return os.environ.get("GITHUB_ACTIONS") == "true"


def gh(args: list, pat: str, value: Optional[str] = None) -> None:
    """실패하면 SaveError. 값과 PAT 는 인자나 메시지에 넣지 않는다."""
    try:
        r = subprocess.run(["gh", *args], input=value or "", text=True, capture_output=True, timeout=60,
                           env={**os.environ, "GH_TOKEN": pat})
    except (OSError, subprocess.TimeoutExpired) as e:
        raise SaveError(f"gh 실행 실패 ({type(e).__name__})") from None
    if r.returncode:
        err = r.stderr.replace(pat, "***")
        raise SaveError(f"gh {' '.join(args[:3])} 실패: {(err.replace(value, '***') if value else err).strip()[:300]}")


def gh_target() -> list:
    name = os.environ.get("MKT_GH_ENVIRONMENT")
    return ["--repo", os.environ["GITHUB_REPOSITORY"], *(["--env", name] if name else [])]


def preflight(env: Env) -> None:
    """갱신하면 이전 토큰이 무효가 될 수 있으므로 저장할 수 있는지 먼저 본다."""
    if in_ci():
        if not env.get("MKT_GH_SECRETS_PAT"):
            raise SaveError("CI 에서 새 토큰을 저장할 MKT_GH_SECRETS_PAT 가 없어 갱신하지 않음")
        gh(["secret", "list", *gh_target()], env["MKT_GH_SECRETS_PAT"])
    elif not os.access(ENV_FILE if ENV_FILE.exists() else ENV_FILE.parent, os.W_OK):
        raise SaveError(f"{ENV_FILE.name} 에 쓸 수 없어 갱신하지 않음")


def save_to_github(values: Env, pat: str, sleep: Callable[[float], None] = time.sleep) -> None:
    """하나가 실패해도 나머지는 저장한다."""
    def put(k: str, v: str) -> Optional[str]:
        for wait in (2, 5, None):
            try:
                return gh(["secret", "set", k, *gh_target()], pat, v)
            except SaveError as e:
                if wait is None:
                    return str(e)
                sleep(wait)
    failed = {k: err for k, v in values.items() if (err := put(k, v))}
    if failed:
        raise SaveError("; ".join(f"{k}: {e}" for k, e in failed.items()))


def save(values: Env, env: Env) -> None:
    if in_ci():
        return save_to_github(values, env["MKT_GH_SECRETS_PAT"])
    try:
        save_env(values, ENV_FILE)
    except (OSError, ValueError) as e:
        raise SaveError(f"{ENV_FILE.name} 저장 실패 ({type(e).__name__})") from None


# ---------------------------------------------------------------- 갱신

def refreshed_times() -> dict:
    p = store.state_dir() / "tokens.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def record_refresh(channel_id: str) -> None:
    """시각만 남긴다 (토큰 값 없음)."""
    with store.locked():
        p = store.state_dir() / "tokens.json"
        tmp = p.with_name("tokens.json.tmp")
        tmp.write_text(json.dumps({**refreshed_times(), channel_id: store.now_iso()}, indent=1, sort_keys=True) + "\n")
        os.replace(tmp, p)


def loud(env: Env, text: str, key: str = "") -> None:
    safe = slack.mask(text, env)
    log(f"!!! {safe}")
    if in_ci():
        print("::error::" + safe.replace("%", "%25").replace("\r", " ").replace("\n", " "), file=sys.stderr, flush=True)
    slack.notify_once(env, key, safe) if key else slack.notify(env, safe)


def refresh_one(ch: Channel, env: Env) -> dict:
    day = store.now_iso()[:10]
    try:
        values = {k: str(v) for k, v in ch.refresh(channel_env(ch, env)).items()}
    except Exception as e:  # noqa: BLE001 - 다음 채널은 계속한다
        msg = slack.mask(f"{type(e).__name__}: {e}", env)
        loud(env, f"{ch.label}: 토큰 갱신 실패. {msg}", f"refresh:{ch.id}:{day}")
        return {"channel": ch.id, "ok": False, "error": msg}
    if not values:
        return {"channel": ch.id, "ok": True, "saved": [], "note": "갱신할 필요 없음"}
    try:
        save(values, env)
    except SaveError as e:
        msg = slack.mask(str(e), {**env, **{f"{k}_TOKEN": v for k, v in values.items()}})
        loud(env, f"{ch.label}: 새 토큰 저장 실패. 이전 토큰이 이미 무효일 수 있으니 재발급하세요 ({', '.join(values)}). {msg}")
        return {"channel": ch.id, "ok": False, "lost": sorted(values), "error": msg}
    try:
        record_refresh(ch.id)
    except OSError as e:
        log(f"{ch.id}: 갱신 시각 기록 실패 ({type(e).__name__})")
    return {"channel": ch.id, "ok": True, "saved": sorted(values)}


def refresh(channel: Optional[str] = None, due_days: float = DUE_DAYS, dry_run: bool = False,
            now: Optional[datetime] = None) -> list:
    """channel 을 지정하면 만료일과 무관하게 갱신한다."""
    env, t = read_env(), now or datetime.now(timezone.utc)
    if channel:
        ch = get_channel(channel)
        missing = missing_env(ch, channel_env(ch, env))
        if not ch.refresh or missing:
            raise store.StoreError(f"{ch.label}: " + (f"설정 누락 {', '.join(missing)}" if missing else "자동 갱신을 지원하지 않음"))
        targets = [ch]
    else:
        times = refreshed_times()
        targets = [get_channel(r["channel"]) for r in statuses(env, t)
                   if needs_refresh(r, due_days, times.get(r["channel"]), t)]
    if dry_run or not targets:
        return [{"channel": c.id, "dry_run": True} for c in targets]
    try:
        preflight(env)
    except SaveError as e:
        loud(env, str(e), f"refresh-preflight:{t.date()}")
        return [{"channel": c.id, "ok": False, "error": slack.mask(str(e), env)} for c in targets]
    return [refresh_one(c, env) for c in targets]
