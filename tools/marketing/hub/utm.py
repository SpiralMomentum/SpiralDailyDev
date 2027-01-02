from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def with_utm(link: str, channel: str, app: str, campaign: str) -> str:
    """utm_* 이 이미 있으면 유지한다 (순수 함수)."""
    if not link:
        return link
    u = urlsplit(link)
    have = parse_qsl(u.query, keep_blank_values=True)
    add = {"utm_source": channel, "utm_medium": "social", "utm_campaign": f"{app}_{campaign}"}
    return urlunsplit(u._replace(query=urlencode(have + [(k, v) for k, v in add.items() if k not in dict(have)])))
