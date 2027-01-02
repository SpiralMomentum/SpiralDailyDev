"""설정 읽기·쓰기. 값은 로그에 남기지 않는다."""
from __future__ import annotations

import fcntl
import os
import re
from pathlib import Path
from typing import Mapping

from common.envfile import ENV_FILE, merge_sources, parse_env
from hub.contract import Channel


def read_env(path: Path = ENV_FILE, environ: Mapping[str, str] | None = None) -> dict:
    """MKT_*, SLACK_* 만 담는다."""
    file_vals = parse_env(path.read_text(encoding="utf-8")) if path.exists() else {}
    merged = merge_sources(file_vals, os.environ if environ is None else environ)
    return {k: v for k, v in merged.items() if k.startswith(("MKT_", "SLACK_"))}


def channel_env(ch: Channel, env: Mapping[str, str]) -> dict:
    return {**{k.name: k.default for k in ch.env if k.default}, **env}


def updated_text(text: str, values: Mapping[str, str]) -> str:
    """같은 키의 줄은 바꾸고 없는 키는 끝에 붙인다. 주석과 순서는 유지 (순수 함수)."""
    for bad in (k for k, v in values.items() if "\n" in v or "\r" in v):
        raise ValueError(f"{bad}: 줄바꿈이 있는 값은 저장할 수 없음")
    def key_of(line: str) -> str:
        m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
        return m.group(1) if m else ""
    lines = text.splitlines()
    present = {key_of(line) for line in lines}
    return "\n".join([f"{key_of(l)}={values[key_of(l)]}" if key_of(l) in values else l for l in lines]
                     + [f"{k}={v}" for k, v in values.items() if k not in present]) + "\n"


def save_env(values: Mapping[str, str], path: Path = ENV_FILE) -> None:
    """원자적 교체, 권한 600. 동시에 저장해도 서로의 값을 덮지 않게 잠근다."""
    with path.with_name(path.name + ".save.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        text = updated_text(path.read_text(encoding="utf-8") if path.exists() else "", values)
        tmp = path.with_name(path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            os.fchmod(fd, 0o600)   # 이전에 남은 임시 파일의 권한을 물려받지 않게
            f.write(text)
        os.replace(tmp, path)
