"""기존 instagram/threads 원장과 job 정의를 허브 저장소의 published 홍보물로 가져온다.

원장과 job 은 읽기만 한다. ID 가 채널과 media_id 로 정해지므로 여러 번 실행해도 중복되지 않는다.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Mapping, Optional

from common import ledger
from common.envfile import MARKETING_DIR
from common.hosting import is_url
from hub import store
from instagram import publisher as ig
from threads import publisher as th

Row = Mapping[str, Any]
SOURCES = {"instagram": (ig.load_job, "caption"), "threads": (th.load_job, "text")}
TYPES = {"reel": "video"}


# ---------------------------------------------------------------- 순수 함수

def post_id(channel: str, media_id: str) -> str:
    return f"legacy-{channel}-{re.sub(r'[^a-z0-9_-]+', '-', str(media_id).lower())}"


def app_of(name: str, apps: list) -> str:
    """job 이름의 앞부분과 일치하는 가장 긴 앱 ID."""
    return next((a for a in sorted(apps, key=len, reverse=True) if name == a or name.startswith(f"{a}_")), "unknown")


def match_job(row: Row, jobs: list) -> tuple:
    """(job, 근거). 내용 해시가 같은 job 을 우선하고, 없으면 이름으로 찾는다."""
    by_key = next((j for j in jobs if j["key"] and j["key"] == row.get("key")), None)
    by_name = next((j for j in jobs if j["job"].get("name") and j["job"]["name"] == row.get("job_name")), None)
    found = by_key or by_name
    return (found["job"] if found else {}), ("content" if by_key else "name" if by_name else None)


def to_post(channel: str, row: Row, job: Row, match: Optional[str], app: str, media: list, missing: list) -> dict:
    at = store.parse_time(row.get("published_at") or row["recorded_at"]).isoformat()
    note = {"content": "기존 원장에서 가져옴 (내용 일치)",
            "name": "기존 원장에서 가져옴 (이름으로 연결, 실제 게시 내용과 다를 수 있음)"}.get(match, "기존 원장에서 가져옴 (job 정의 없음)")
    return {
        "id": post_id(channel, row["media_id"]), "app": app, "campaign": "default", "channel": channel,
        "type": TYPES.get(row["type"], row["type"]), "title": "", "text": job.get(SOURCES[channel][1]) or "", "media": media,
        "link": job.get("link") or "", "tags": [job["topic"]] if job.get("topic") else [],
        "options": {}, "ai_generated": False, "status": "published", "scheduled_at": None, "created_at": at, "updated_at": at,
        "approval": None, "error": None, "metrics": None, "source": "legacy",
        "result": {"media_id": str(row["media_id"]), "permalink": row.get("permalink"), "published_at": at},
        "legacy": {"key": row.get("key"), "job_name": row.get("job_name"), "match": match, "missing_media": missing},
        "history": [{"at": at, "status": "published", "note": note}],
    }


# ---------------------------------------------------------------- 파일

def load_jobs(root: Path, channel: str) -> tuple:
    """([{job, key}], 경고). 미디어가 없어 해시를 만들 수 없으면 key=None."""
    load, field = SOURCES[channel]
    jobs, warnings = [], []
    for path in sorted((root / channel / "jobs").glob("*.yaml")):
        try:
            job = load(path)
        except Exception as e:  # noqa: BLE001 - 깨진 job 하나가 전체 가져오기를 막지 않게 한다
            warnings.append(f"{channel}/jobs/{path.name}: {type(e).__name__}")
            continue
        try:
            key = ledger.content_key(job, field)
        except OSError:
            key = None
        jobs.append({"job": job, "key": key})
    return jobs, warnings


def import_channel(root: Path, channel: str, apps: list) -> dict:
    rows = ledger.read_ledger(root / channel / "state" / "published.jsonl")
    gone = ledger.deleted_ids(rows)
    alive = [r for r in rows if r.get("status") == "published" and r.get("media_id") not in gone]
    jobs, warnings = load_jobs(root, channel)
    created, skipped = [], []
    for row in alive:
        pid = post_id(channel, row["media_id"])
        job, match = match_job(row, jobs)
        sources = job.get("media") or []
        missing = [Path(m).name for m in sources if not is_url(m) and not Path(m).is_file()]
        with store.locked():
            if (store.state_dir() / "posts" / f"{pid}.json").exists():
                skipped.append(pid)
                continue
            media = [store.store_media(m) for m in sources if is_url(m) or Path(m).is_file()]
            store._write(to_post(channel, row, job, match, app_of(row.get("job_name") or "", apps), media, missing))
        created.append(pid)
        warnings += [f"{pid}: 미디어 없음 {m}" for m in missing]
    return {"created": created, "skipped": skipped, "deleted": len(gone), "warnings": warnings}


def import_legacy(root: Path = MARKETING_DIR) -> dict:
    if not any((root / c / "state" / "published.jsonl").is_file() for c in SOURCES):
        raise store.StoreError(f"원장이 없음: {root}/{{{','.join(SOURCES)}}}/state/published.jsonl")
    apps = [p.stem for p in (root / "apps").glob("*.yaml") if not p.stem.startswith("_")]
    done = {c: import_channel(root, c, apps) for c in SOURCES}
    return {k: ([x for r in done.values() for x in r[k]] if k != "deleted" else sum(r[k] for r in done.values()))
            for k in ("created", "skipped", "deleted", "warnings")}
