from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Command:
    name: str
    help: str
    run: Callable[[Any], tuple]   # argparse.Namespace -> (JSON 가능한 객체, 종료 코드)
    args: tuple = ()              # ((("--app",), {"required": True}), ...)
