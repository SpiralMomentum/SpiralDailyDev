"""Meta 계열 기존 원장 가져오기."""
from __future__ import annotations

from pathlib import Path

from common.envfile import MARKETING_DIR
from hub.commands import Command
from hub.legacy import import_legacy

COMMANDS = (
    Command("import-legacy", "기존 instagram/threads 원장을 게시 완료 홍보물로 가져오기",
            lambda a: (import_legacy(Path(a.root).expanduser().resolve()), 0),
            ((("--root",), {"default": str(MARKETING_DIR), "help": "원장이 있는 tools/marketing 폴더 (다른 체크아웃 가능)"}),)),
)
