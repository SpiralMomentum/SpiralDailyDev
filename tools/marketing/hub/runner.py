"""예약 게시 실행기: 승인 수집 -> 예약 시각이 지난 건 게시 -> 알림. 로컬 worker 와 CI 가 같이 쓴다.

이중 게시 방지 (CI 러너가 중간에 죽는 경우)
  1. 게시 직전 state/claims/<id>.json 을 쓰고 상태 브랜치에 푸시한다. 푸시하지 못하면 게시하지 않는다.
  2. 게시 결과를 저장한 뒤 claim 을 지운다.
  3. 30분 넘게 남은 claim 은 실행이 중간에 죽었다는 뜻이다. 원격 상태가 아직 approved 여도 게시됐을 수
     있으므로 needs_check 로 옮겨 사람이 확인한다.
MKT_STATE_GIT=1 이면 상태 폴더를 marketing-state 브랜치의 체크아웃으로 보고 동기화한다.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import secrets
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Optional

from hub import engine, slack, store, tokens
from hub.contract import missing_env
from hub.env import channel_env, read_env
from hub.registry import get_channel

Env = Mapping[str, str]
Post = Mapping[str, Any]
STALE = timedelta(minutes=30)
BACKOFF_MIN = (1, 2, 4, 8)
RETRY_NOTE = "자동 재시도"
STATE_BRANCH = "marketing-state"
STATE_PATHS = ("posts", "media", "claims", "slack.json", "tokens.json")
GIT_ID = ("-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
          "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null")
BAD = ("failed", "needs_check", "error")


def log(msg: str) -> None:
    print(f"[runner] {msg}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------- 순수 함수

def retries_done(post: Post) -> int:
    """마지막 사람 승인 이후의 자동 재시도 횟수."""
    n = 0
    for h in reversed(post.get("history", [])):
        if h["status"] == "approved":
            if not h["note"].startswith(RETRY_NOTE):
                break
            n += 1
    return n


def retry_at(post: Post) -> Optional[datetime]:
    """다음 자동 재시도 시각. 대상이 아니면 None (needs_check 는 항상 None)."""
    err, n = post.get("error") or {}, retries_done(post)
    if (post["status"] != "failed" or not err.get("transient") or not post.get("scheduled_at")
            or not store.approval_valid(post) or n >= len(BACKOFF_MIN)):
        return None
    return store.parse_time(err["at"]) + timedelta(minutes=BACKOFF_MIN[n])


def is_old(at: str, now: datetime) -> bool:
    return now - store.parse_time(at) > STALE


# ---------------------------------------------------------------- 상태 브랜치

def git_mode() -> bool:
    return os.environ.get("MKT_STATE_GIT") == "1"


def _git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    try:
        r = subprocess.run(["git", "-C", str(store.state_dir()), *GIT_ID, *args], capture_output=True, text=True,
                           timeout=180, env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_EDITOR": "true"})
    except subprocess.TimeoutExpired:
        raise store.StoreError(f"git {args[0]} 시간 초과") from None
    if check and r.returncode:
        raise store.StoreError(f"git {args[0]} 실패: {(r.stderr or r.stdout).strip()[-300:]}")
    return r


def _check_state_repo() -> None:
    """코드 저장소에 잘못 커밋하지 않도록 상태 폴더가 상태 브랜치 체크아웃의 최상위인지 확인한다."""
    top = _git("rev-parse", "--show-toplevel").stdout.strip()
    branch = _git("symbolic-ref", "--short", "HEAD").stdout.strip()
    if Path(top).resolve() != store.state_dir().resolve() or branch != STATE_BRANCH:
        raise store.StoreError(f"MKT_STATE_DIR 이 {STATE_BRANCH} 브랜치의 체크아웃이 아님")


def _push(remote: str, attempts: int, sleep: Callable[[float], None]) -> bool:
    for n in range(attempts):
        _git("fetch", "-q", remote, STATE_BRANCH)
        if _git("rebase", "-q", "--autostash", "FETCH_HEAD", check=False).returncode:
            _git("rebase", "--abort", check=False)
            raise store.StoreError("상태 브랜치 충돌: 같은 홍보물이 다른 곳에서도 바뀜")
        if _git("rev-list", "--count", "FETCH_HEAD..HEAD").stdout.strip() == "0":
            return False
        if _git("push", "-q", remote, f"HEAD:refs/heads/{STATE_BRANCH}", check=False).returncode == 0:
            return True
        if n < attempts - 1:
            sleep(2 ** n)
    raise store.StoreError("상태 브랜치 푸시 실패")


def sync_state(message: str, attempts: int = 4, sleep: Callable[[float], None] = time.sleep) -> bool:
    """커밋하고 원격 위로 rebase 해서 푸시한다. 푸시했으면 True. 같은 파일이 충돌하면 StoreError.

    실패하면 이번 커밋을 풀어 파일 변경만 남긴다 (막힌 claim 이 다음 저장까지 막지 않게).
    """
    _check_state_repo()
    remote = _git("config", f"branch.{STATE_BRANCH}.remote", check=False).stdout.strip() or "origin"
    with store.locked():
        names = [n for n in STATE_PATHS if (store.state_dir() / n).exists() or _git("ls-files", "--", n).stdout]
        if names:
            _git("add", "-A", "--", *names, ":(exclude,glob)**/*.tmp")
        changed = bool(_git("diff", "--cached", "--quiet", check=False).returncode)
        if changed:
            _git("commit", "-q", "-m", message)
        try:
            return _push(remote, attempts, sleep)
        except store.StoreError:
            if changed:
                _git("reset", "-q", "--mixed", "HEAD~1", check=False)
            raise


def checkpoint(message: str) -> None:
    if git_mode():
        sync_state(message)


# ---------------------------------------------------------------- claim

def claim_path(post_id: str) -> Path:
    return store.state_dir() / "claims" / f"{post_id}.json"


def write_claim(post_id: str) -> bool:
    """이미 있으면 False. nonce 때문에 두 실행의 claim 은 내용이 달라 rebase 에서 충돌한다."""
    p = claim_path(post_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        with p.open("x", encoding="utf-8") as f:
            json.dump({"at": store.now_iso(), "nonce": secrets.token_hex(8)}, f)
        return True
    except FileExistsError:
        return False


def _claim_time(p: Path) -> str:
    try:
        return json.loads(p.read_text(encoding="utf-8"))["at"]
    except (ValueError, KeyError):
        return "1970-01-01T00:00:00+00:00"  # 쓰다 만 파일


def to_needs_check(post: Post) -> dict:
    err = {"at": store.now_iso(), "message": "게시 도중 실행이 중단됨. 채널에서 게시 여부를 확인하세요",
           "code": None, "transient": False}
    if post["status"] == "approved":
        store.transition(post["id"], "publishing", "중단된 실행의 기록 발견")
    return store.transition(post["id"], "needs_check", "실행 중단", error=err)


def recover_stale(now: datetime) -> list:
    """오래된 claim 과 publishing 을 needs_check 로 옮긴다."""
    moved = []
    for p in sorted((store.state_dir() / "claims").glob("*.json")):
        if not is_old(_claim_time(p), now):
            continue
        try:
            post = store.get(p.stem)
            if post["status"] in ("approved", "publishing"):
                moved.append(to_needs_check(post))
        except store.StoreError as e:
            log(f"{p.stem}: {e}")
        p.unlink(missing_ok=True)
    for post in store.list_posts(lambda p: p["status"] == "publishing" and is_old(p["updated_at"], now)):
        try:
            moved.append(to_needs_check(post))
        except store.StoreError as e:
            log(str(e))
    return moved


# ---------------------------------------------------------------- 실행 단계

def requeue(now: datetime) -> list:
    """재시도 시각이 된 일시 오류 건을 approved 로 되돌린다. 잠들어 기다리지 않는다."""
    done = []
    for post in store.list_posts(lambda p: p["status"] == "failed"):
        at = retry_at(post)
        if at and at <= now:
            try:
                store.transition(post["id"], "approved", f"{RETRY_NOTE} {retries_done(post) + 1}/{len(BACKOFF_MIN)}")
                done.append(post["id"])
            except store.StoreError as e:
                log(str(e))
    return done


def summary(post: Post) -> dict:
    return {"id": post["id"], "status": post["status"], "permalink": (post.get("result") or {}).get("permalink"),
            "error": (post.get("error") or {}).get("message")}


def publish_one(post_id: str, env: Env) -> dict:
    """claim 을 원격에 남긴 뒤 게시한다."""
    if not write_claim(post_id):
        return {"id": post_id, "status": "claimed", "error": "다른 실행이 처리 중이거나 중단됨 (30분 뒤 확인 필요로 이동)"}
    try:
        checkpoint(f"claim {post_id}")
    except (store.StoreError, OSError) as e:
        claim_path(post_id).unlink(missing_ok=True)
        return {"id": post_id, "status": "checkpoint_failed", "error": str(e)}
    try:
        out = summary(engine.publish(post_id, env))
    except store.StoreError as e:
        out = {"id": post_id, "status": "blocked", "error": str(e)}
    except Exception as e:  # noqa: BLE001 - 나머지 건은 계속 처리한다
        out = {"id": post_id, "status": "error", "error": slack.mask(f"{type(e).__name__}: {e}", env)}
    try:
        # publishing 으로 남았으면 결과를 모르는 것이므로 claim 을 남겨 나중에 needs_check 로 옮긴다
        if store.get(post_id)["status"] != "publishing":
            claim_path(post_id).unlink(missing_ok=True)
    except (store.StoreError, OSError, ValueError) as e:
        log(f"{post_id}: claim 정리 실패 {e}")
    return out


def failure_note(post: Post) -> str:
    at = retry_at(post)
    return (f"재시도: {at.isoformat()} 이후 자동 ({retries_done(post) + 1}/{len(BACKOFF_MIN)})" if at
            else "재시도: 자동으로 하지 않음. 확인이 필요합니다")


MESSAGES: Mapping[str, Callable[[Mapping[str, Any], Post], str]] = {
    "published": lambda r, p: f"게시 완료 (SUCCESS)\n링크: {r.get('permalink') or '없음'}",
    "manual_ready": lambda r, p: "직접 올릴 자료가 준비됨 (WAITING_FOR_USER)",
    "failed": lambda r, p: f"게시 실패 (FAILED)\n원인: {r['error']}\n{failure_note(p)}",
    "needs_check": lambda r, p: f"게시 여부 확인 필요 (WAITING_FOR_USER)\n원인: {r['error']}\n"
                                "채널에서 확인한 뒤 hub resolve 로 확정하세요. 자동 재시도하지 않습니다",
    "blocked": lambda r, p: f"게시하지 못함 (WAITING_FOR_USER)\n원인: {r['error']}",
    "error": lambda r, p: f"예상 밖 오류 (FAILED)\n원인: {r['error']}",
}


def report(env: Env, r: Mapping[str, Any]) -> bool:
    """알렸거나 알릴 필요가 없으면 True. 같은 문제는 한 번만 알린다."""
    if r["status"] not in MESSAGES:
        return True
    try:
        post = store.get(r["id"])
        stamp = r["error"] if r["status"] in ("blocked", "error") else post["updated_at"]
        text = f"{MESSAGES[r['status']](r, post)}\nID: {r['id']}\n채널: {post['app']} / {post['channel']}"
        return slack.notify_once(env, f"{r['id']}:{r['status']}:{stamp}"[:300], text, r["id"])
    except (store.StoreError, OSError, ValueError, KeyError) as e:
        log(f"알림 준비 실패: {e}")
        return False


@contextlib.contextmanager
def single_run() -> Iterator[bool]:
    """같은 상태 폴더에서 실행기가 겹치지 않게 한다. 이미 실행 중이면 False."""
    d = store.state_dir()
    d.mkdir(parents=True, exist_ok=True)
    with (d / ".run.lock").open("w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


def plan(now: datetime, env: Env) -> dict:
    """--dry-run: 아무것도 바꾸거나 보내지 않는다."""
    def row(post: Post) -> dict:
        try:
            ch = get_channel(post["channel"])
            missing = [] if ch.manual else missing_env(ch, channel_env(ch, env))
            return {"id": post["id"], "scheduled_at": post["scheduled_at"],
                    "problems": engine.problems(post, ch) + [f"설정 누락: {m}" for m in missing]}
        except (KeyError, ValueError, OSError) as e:
            return {"id": post["id"], "scheduled_at": post["scheduled_at"], "problems": [str(e)]}
    return {"dry_run": True, "due": [row(p) for p in engine.due(now)],
            "retry": [p["id"] for p in store.list_posts() if (at := retry_at(p)) and at <= now],
            "stale": [p["id"] for p in store.list_posts(lambda p: p["status"] == "publishing" and is_old(p["updated_at"], now))],
            "pending": [p["id"] for p in store.list_posts(lambda p: p["status"] == "pending")]}


def run_due(limit: int = 10, dry_run: bool = False, now: Optional[datetime] = None) -> tuple:
    """(결과, 종료 코드)"""
    env, t = read_env(), now or datetime.now(timezone.utc)
    if dry_run:
        return plan(t, env), 0
    with single_run() as mine:
        if not mine:
            return {"skipped": "다른 실행기가 동작 중"}, 0
        checkpoint("sync")
        stale = [summary(p) for p in recover_stale(t)]
        for r in stale:
            report(env, r)
        decisions = slack.collect_approvals(env)
        retried = requeue(t)
        results: list = []
        for post in engine.due(t)[:max(limit, 0)]:
            r = publish_one(post["id"], env)
            results.append({**r, "notified": report(env, r)})
            if r["status"] == "checkpoint_failed":
                slack.notify_once(env, f"checkpoint:{t.date()}", f"상태 저장소에 푸시하지 못해 게시를 멈춤\n원인: {r['error']}")
                break
        requested = slack.request_approvals(env)
        try:
            expiring = tokens.alert_expiring(env, t)
        except Exception as e:  # noqa: BLE001 - 알림은 본 작업과 무관하다
            log(f"토큰 알림 실패: {slack.mask(str(e), env)}")
            expiring = []
        checkpoint("run-due")
    bad = bool(stale) or any(r["status"] in (*BAD, "checkpoint_failed") or (r["status"] == "blocked" and not r["notified"])
                             for r in results)
    return {"results": results, "stale": stale, "decisions": decisions, "retried": retried,
            "requested": requested, "expiring": expiring}, int(bad)


def worker(interval: float = 60, limit: int = 10, sleep: Callable[[float], None] = time.sleep,
           rounds: Optional[int] = None) -> int:
    """Ctrl+C 로 멈출 때까지 반복한다. 한 번의 오류로 끝나지 않는다. 실행한 횟수를 돌려준다."""
    n = 0
    try:
        while rounds is None or n < rounds:
            try:
                out, _ = run_due(limit)
                if any(out.get(k) for k in ("results", "stale", "decisions", "retried", "requested")):
                    log(json.dumps(out, ensure_ascii=False, default=str))
            except Exception as e:  # noqa: BLE001
                log(f"실행 오류: {slack.mask(f'{type(e).__name__}: {e}', read_env())}")
            n += 1
            sleep(max(interval, 5))
    except KeyboardInterrupt:
        log("중지")
    return n
