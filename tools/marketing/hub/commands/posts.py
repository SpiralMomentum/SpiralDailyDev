"""홍보물 기본 명령."""
from __future__ import annotations

import getpass
import json
from pathlib import Path

from hub import engine, store
from hub.commands import Command
from hub.contract import missing_env
from hub.env import channel_env, read_env
from hub.registry import all_channels, get_channel

ID = (("id",), {})
CREATE_KEYS = frozenset({"app", "channel", "type", "text", "title", "media", "link", "tags", "options", "campaign",
                         "ai_generated", "scheduled_at"})


def brief(p: dict) -> dict:
    return {k: p.get(k) for k in ("id", "app", "channel", "type", "status", "scheduled_at", "result", "error")}


def load_spec(path: Path) -> dict:
    """YAML/JSON 홍보물 정의. media 상대 경로는 파일 기준."""
    import yaml
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if set(raw) - CREATE_KEYS:
        raise ValueError(f"알 수 없는 항목: {', '.join(sorted(set(raw) - CREATE_KEYS))}")
    return {**raw, "media": [m if m.startswith("http") else str((path.parent / m).resolve()) for m in raw.get("media", [])]}


def create(a):
    spec = load_spec(Path(a.file))
    get_channel(spec["channel"])
    return brief(store.create(**spec, source="file")), 0


def listing(a):
    return [brief(p) for p in store.list_posts(lambda p: (not a.status or p["status"] == a.status)
                                               and (not a.channel or p["channel"] == a.channel))], 0


def approve(a):
    return brief(engine.approve(a.id, getpass.getuser(), store.content_key(store.get(a.id)))), 0


def publish(a):
    p = engine.publish(a.id)
    return brief(p), 0 if p["status"] in ("published", "manual_ready") else 1


def resolve(a):
    fields = {"result": {"media_id": a.media_id, "permalink": a.url, "published_at": store.now_iso()}} if a.to == "published" else {}
    return brief(store.transition(a.id, a.to, "사람이 확인", **fields)), 0


def channels(a):
    env = read_env()
    return [{"id": c.id, "label": c.label, "manual": c.manual, "types": list(c.types),
             "ready": not missing_env(c, channel_env(c, env)), "missing": missing_env(c, channel_env(c, env)),
             "setup_url": c.setup_url} for c in all_channels().values()], 0


def check(a):
    c = get_channel(a.channel)
    env = channel_env(c, read_env())
    missing = missing_env(c, env)
    if missing:
        return {"channel": c.id, "ready": False, "missing": missing}, 2
    return {"channel": c.id, "ready": True, "account": dict(c.check(env)) if c.check else None}, 0


def delete(a):
    if not a.yes:
        raise ValueError("실제 게시물을 지웁니다. 확인했으면 --yes 를 붙이세요")
    return brief(engine.delete(a.id)), 0


SHARED_ENV = (
    ("Slack 승인·알림 (봇 권한: chat:write, files:write, reactions:read. 채널에 봇 초대)",
     ("SLACK_BOT_TOKEN", "SLACK_CHANNEL_ID", "SLACK_APPROVER_IDS")),
    ("미디어 저장소 S3/R2/GCS (Instagram, Threads 운영용. 비우면 임시 호스팅 uguu.se)",
     ("MKT_STORAGE_ENDPOINT", "MKT_STORAGE_BUCKET", "MKT_STORAGE_REGION", "MKT_STORAGE_ACCESS_KEY",
      "MKT_STORAGE_SECRET_KEY", "MKT_STORAGE_PUBLIC_BASE")),
)


def env_template() -> str:
    """채널 정의에서 만드는 .env 양식 (순수). 선택 키는 주석으로 둔다."""
    def line(k) -> str:
        return f"# {k.help}\n" + (f"{k.name}=" if k.required else f"# (선택) {k.name}={k.default}")
    channel = [f"## {c.label}" + (f"  {c.setup_url}" if c.setup_url else "") + "\n" + "\n".join(line(k) for k in c.env)
               for c in all_channels().values() if c.env]
    shared = [f"## {title}\n" + "\n".join(f"{k}=" for k in keys) for title, keys in SHARED_ENV]
    head = "# tools/marketing/.env 로 복사해 쓸 채널의 값만 채운다. 이 파일은 `hub env-template` 으로 만든다."
    return "\n\n".join([head, *channel, *shared]) + "\n"


def write_template(a):
    path = Path(__file__).resolve().parents[2] / "env.example"
    path.write_text(env_template(), encoding="utf-8")
    return {"written": str(path)}, 0


COMMANDS = (
    Command("delete", "게시된 홍보물을 채널에서 삭제", delete, (ID, (("--yes",), {"action": "store_true"}))),
    Command("env-template", "env.example 다시 만들기", write_template),
    Command("create", "YAML/JSON 정의로 초안 만들기", create, ((("file",), {}),)),
    Command("list", "홍보물 목록", listing, ((("--status",), {"choices": store.STATUSES}), (("--channel",), {}))),
    Command("show", "홍보물 한 건 전체", lambda a: (store.get(a.id), 0), (ID,)),
    Command("submit", "검증 후 승인 요청", lambda a: (brief(engine.submit(a.id)), 0), (ID,)),
    Command("approve", "승인 (현재 저장된 내용 기준)", approve, (ID,)),
    Command("reject", "반려", lambda a: (brief(engine.reject(a.id, getpass.getuser(), a.reason)), 0), (ID, (("--reason",), {"default": ""}))),
    Command("publish", "승인된 홍보물 게시", publish, (ID,)),
    Command("resolve", "needs_check/manual_ready 를 사람이 확정", resolve,
            (ID, (("to",), {"choices": ("published", "failed")}), (("--url",), {"default": None}), (("--media-id",), {"default": ""}))),
    Command("channels", "채널별 설정 상태", channels),
    Command("check", "계정 조회 (읽기 전용)", check, ((("channel",), {}),)),
)
