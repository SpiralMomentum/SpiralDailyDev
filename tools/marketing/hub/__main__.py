"""마케팅 허브 CLI. 실행: python tools/marketing/hub <명령> (도움말: -h)

hub/commands/*.py 의 COMMANDS = (Command(...), ...) 를 모아 명령을 만든다.
stdout 은 JSON 한 줄, 로그는 stderr. 종료 코드: 0 성공, 1 실행 오류, 2 입력·승인·설정 문제
"""
from __future__ import annotations

import argparse
import importlib
import json
import pkgutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # tools/marketing

from common.http_api import ApiError  # noqa: E402
from hub import commands as pkg  # noqa: E402
from hub.contract import ChannelError  # noqa: E402
from hub.store import StoreError  # noqa: E402


def load_commands() -> list:
    mods = (importlib.import_module(f"hub.commands.{m.name}") for m in pkgutil.iter_modules(pkg.__path__))
    return [c for m in mods for c in getattr(m, "COMMANDS", ())]


def build_parser(cmds: list) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="hub", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for c in cmds:
        sp = sub.add_parser(c.name, help=c.help)
        for flags, kw in c.args:
            sp.add_argument(*flags, **kw)
        sp.set_defaults(run=c.run)
    return p


def main(argv: list | None = None) -> int:
    a = build_parser(load_commands()).parse_args(argv)
    try:
        out, code = a.run(a)
    except (StoreError, KeyError, ValueError) as e:
        out, code = {"error": str(e.args[0] if e.args else e)}, 2
    except (ChannelError, ApiError, OSError, RuntimeError) as e:
        out, code = {"error": str(e)}, 1
    print(json.dumps(out, ensure_ascii=False, default=str))
    return code


if __name__ == "__main__":
    sys.exit(main())
