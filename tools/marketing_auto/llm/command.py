"""외부 CLI 백엔드(예: `claude -p`). 프롬프트는 stdin, 응답은 stdout."""
from __future__ import annotations

import json
import shlex
import subprocess

from marketing_auto.llm.base import ProviderUnavailable


def build_prompt(messages: list[dict], schema: dict) -> str:
    parts = [f"[{m['role']}]\n{m['content']}" for m in messages]
    parts.append(json.dumps(schema, ensure_ascii=False))
    return "\n\n".join(parts)


class CommandProvider:
    name = "command"

    def __init__(self, cmd: str, timeout: int = 300):
        self.cmd = cmd
        self.model = cmd
        self.cache_tag = cmd
        self.timeout = timeout

    def generate(self, messages: list[dict], schema: dict) -> str:
        try:
            r = subprocess.run(
                shlex.split(self.cmd), input=build_prompt(messages, schema),
                capture_output=True, text=True, timeout=self.timeout,
            )
        except (FileNotFoundError, PermissionError) as e:
            raise ProviderUnavailable(f"실행할 수 없다: {self.cmd}") from e
        except subprocess.TimeoutExpired as e:
            raise RuntimeError(f"명령 시간 초과({self.timeout}s): {self.cmd}") from e
        if r.returncode != 0:
            raise RuntimeError(f"명령 실패(exit {r.returncode}): {r.stderr[:500]}")
        return r.stdout
