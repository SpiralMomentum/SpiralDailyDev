"""운영 명령: 예약 실행, 상시 실행, 토큰, 지표, 상태 동기화."""
from __future__ import annotations

from hub import metrics, runner, tokens
from hub.commands import Command
from hub.env import read_env

LIMIT = (("--limit",), {"type": int, "default": 10, "help": "한 번에 게시할 최대 건수"})
DRY = (("--dry-run",), {"action": "store_true"})


def refresh(a):
    rows = tokens.refresh(a.channel, a.due_days, a.dry_run)
    return rows, int(any(r.get("ok") is False for r in rows))


COMMANDS = (
    Command("run-due", "Slack 승인 수집 후 예약 시각이 지난 승인 건 게시", lambda a: runner.run_due(a.limit, a.dry_run), (LIMIT, DRY)),
    Command("worker", "run-due 를 로컬에서 계속 반복", lambda a: ({"rounds": runner.worker(a.interval, a.limit)}, 0),
            ((("--interval",), {"type": float, "default": 60, "help": "초"}), LIMIT)),
    Command("tokens", "전 채널 토큰 만료 현황", lambda a: (tokens.statuses(read_env()), 0)),
    Command("refresh", "만료가 가까운 토큰 갱신 후 저장 (--channel 지정 시 만료일과 무관)", refresh,
            ((("--channel",), {}),
             (("--due-days",), {"type": float, "default": tokens.DUE_DAYS}), DRY)),
    Command("metrics", "30일 이내 게시물의 반응 수집", lambda a: (metrics.collect(read_env()), 0)),
    Command("state-sync", "상태 폴더를 marketing-state 브랜치와 동기화 (커밋, rebase, 푸시)",
            lambda a: ({"pushed": runner.sync_state("sync")}, 0)),
)
