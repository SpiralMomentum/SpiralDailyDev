"""channels/ 아래 모듈을 찾아 Channel 을 모은다. 새 채널은 파일 추가만으로 등록된다."""
from __future__ import annotations

import importlib
import pkgutil
import sys
from functools import lru_cache
from types import MappingProxyType
from typing import Callable, Mapping, Optional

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


def renderer(channel_id: str) -> Optional[Callable[[Mapping], str]]:
    """채널을 등록한 channels.* 모듈의 render_text (실제로 게시될 본문). 없으면 None."""
    all_channels()
    for name, m in sorted(sys.modules.items()):
        if name.startswith("channels.") and callable(getattr(m, "render_text", None)):
            own = (m.CHANNEL,) if hasattr(m, "CHANNEL") else getattr(m, "CHANNELS", ())
            if any(c.id == channel_id for c in own):
                return m.render_text
    return None
