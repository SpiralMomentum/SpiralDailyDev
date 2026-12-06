"""CLI 골격. 실행: python3 tools/marketing_auto <cmd>. stdout 은 JSON 한 줄, 로그는 stderr."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse  # noqa: E402
import json  # noqa: E402

import marketing_auto.bridge  # noqa: E402,F401

COMMANDS = ("run", "copy", "compare")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="marketing_auto", description="마케팅 소재 자동 생성 파이프라인")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in COMMANDS:
        sub.add_parser(name)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    print(json.dumps({"ok": False, "error": "not implemented", "cmd": args.cmd}, ensure_ascii=False))
    return 2


if __name__ == "__main__":
    sys.exit(main())
