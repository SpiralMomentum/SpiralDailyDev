"""channels/ 아래 모듈을 찾아 Channel 을 모은다. 새 채널은 파일 추가만으로 등록된다."""
from __future__ import annotations

import importlib
import pkgutil
from functools import lru_cache
from types import MappingProxyType
from typing import Mapping

import channels as pkg
from hub.contract import Channel


@lru_cache(maxsize=1)
def all_channels() -> Mapping[str, Channel]:
    mods = (importlib.import_module(f"channels.{m.name}") for m in pkgutil.iter_modules(pkg.__path__)
            if not m.name.startswith("_"))
    found = [c for m in mods for c in ([m.CHANNEL] if hasattr(m, "CHANNEL") else getattr(m, "CHANNELS", ()))]
    return MappingProxyType({c.id: c for c in sorted(found, key=lambda c: (c.manual, c.id))})


def get_channel(channel_id: str) -> Channel:
    try:
        return all_channels()[channel_id]
    except KeyError:
        raise KeyError(f"알 수 없는 채널: {channel_id} (가능: {', '.join(all_channels())})") from None
