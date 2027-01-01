"""토큰 하나로 게시하는 채널(Telegram, Discord, Bluesky, Mastodon, Dev.to)의 공통 도우미."""
from __future__ import annotations

import io
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from hub import rest
from hub.contract import AmbiguousPublish, ChannelError, Env, Post

# ASCII 만 URL 로 본다. 한국어 조사가 바로 붙은 "https://a.com을" 에서 조사를 떼기 위함이며
# 인코딩하지 않은 한글 경로는 그 앞에서 끊긴다 (Bluesky 공식 Python 예제의 정규식과 같은 범위).
_URL = re.compile(r"https?://[!#-;=?-~]+")
_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp",
        "video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm"}
_FTYP = {b"qt  ": "video/quicktime", b"heic": "image/heic", b"heix": "image/heic", b"mif1": "image/heic",
         b"avif": "image/avif"}


@dataclass(frozen=True)
class Rule:
    """kind("image"|"video") 하나의 허용 형식과 파일당 최대 바이트."""
    mimes: tuple
    max_bytes: int


@dataclass(frozen=True)
class Blob:
    name: str
    data: bytes
    mime: str

    @property
    def kind(self) -> str:
        return self.mime.split("/")[0]


# ---------------------------------------------------------------- 본문 (순수 함수)

def utf16_len(text: str) -> int:
    """BMP 밖 문자(이모지 등)를 2로 센다. 글자 단위가 문서에 없는 채널에서 더 엄격한 쪽으로 쓴다."""
    return len(text.encode("utf-16-le")) // 2


def url_spans(text: str) -> list:
    """(시작, 끝) 목록. 문장 끝 부호와 짝 없는 닫는 괄호는 뺀다."""
    def end(m: re.Match) -> int:
        u = m.group().rstrip(".,;:!?'")
        return m.start() + len(u[:-1] if u.endswith(")") and "(" not in u else u)
    return [(m.start(), end(m)) for m in _URL.finditer(text)]


def hashtags(tags: Iterable[str], text: str = "") -> str:
    """'#태그 #태그'. 글자·숫자·밑줄만 남기고 본문에 이미 있는 태그는 뺀다."""
    names = dict.fromkeys(re.sub(r"\W", "", str(t)) for t in tags)
    return " ".join(f"#{n}" for n in names if n and f"#{n}" not in text.split())


def sections(post: Post, *, tags: bool = True) -> tuple:
    """(본문, 링크, 태그 줄). 본문에 이미 있는 링크는 빈 문자열."""
    text, link = post.get("text", "").strip(), post.get("link") or ""
    return text, "" if link in text.split() else link, hashtags(post.get("tags") or (), text) if tags else ""


def compose(post: Post, *, tags: bool = True) -> str:
    return "\n\n".join(s for s in sections(post, tags=tags) if s)


def options(post: Post) -> Mapping[str, Any]:
    return post.get("options") or {}


def language(post: Post) -> Optional[str]:
    """options.language, 없으면 한글이 있을 때 ko, 그 외 None(플랫폼 기본값)."""
    return options(post).get("language") or ("ko" if re.search("[가-힣]", post.get("text", "")) else None)


def alts(post: Post) -> list:
    """options.alt (문자열 또는 목록)를 미디어 개수에 맞춘다."""
    raw, n = options(post).get("alt") or [], len(post.get("media") or [])
    given = [raw] if isinstance(raw, str) else list(raw)
    return [str(a or "") for a in (given + [""] * n)[:n]]


def alt_errors(post: Post, label: str, limit: Optional[int] = None) -> list:
    raw = options(post).get("alt") or []
    if not isinstance(raw, (str, list, tuple)):
        return [f"{label}: options.alt 는 문자열 또는 목록이어야 함"]
    extra = not isinstance(raw, str) and len(raw) > len(post.get("media") or [])
    long = limit and any(len(a) > limit for a in alts(post))
    return [e for e in (extra and f"{label}: options.alt 가 media 보다 많음",
                        long and f"{label}: 대체 텍스트는 {limit}자 이하") if e]


# ---------------------------------------------------------------- 미디어

def is_url(m: str) -> bool:
    return m.startswith(("https://", "http://"))


def sniff(head: bytes) -> str:
    """앞부분 바이트로 형식을 판별한다. 확장자는 믿지 않는다."""
    if head[4:8] == b"ftyp":
        return _FTYP.get(head[8:12], "video/mp4")
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    magic = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png", b"GIF8": "image/gif",
             b"\x1a\x45\xdf\xa3": "video/webm"}
    return next((mime for sig, mime in magic.items() if head.startswith(sig)), "application/octet-stream")


def blob_error(mime: str, size: int, rules: Mapping[str, Rule]) -> Optional[str]:
    rule = rules.get(mime.split("/")[0])
    if rule is None or mime not in rule.mimes:
        return f"지원하지 않는 형식 {mime} (가능: {', '.join(m for r in rules.values() for m in r.mimes)})"
    return f"{size:,}바이트 > {rule.max_bytes:,}바이트" if size > rule.max_bytes else None


def _media_error(m: str, rules: Mapping[str, Rule]) -> Optional[str]:
    if is_url(m):   # 형식과 용량은 내려받을 때 확인한다
        return None if m.startswith("https://") else "https URL 만 가능"
    p = Path(m)
    if not p.is_file():
        return "파일 없음"
    with p.open("rb") as f:
        return blob_error(sniff(f.read(32)), p.stat().st_size, rules)


def rules_for(post: Post, rules: Mapping[str, Rule], carousel: tuple = ("image",)) -> Mapping[str, Rule]:
    """홍보물 type 에 허용되는 kind 의 규칙만 고른다."""
    kinds = {"image": ("image",), "video": ("video",), "carousel": carousel}.get(post.get("type"), ())
    return {k: rules[k] for k in kinds}


def media_errors(post: Post, label: str, rules: Mapping[str, Rule]) -> list:
    found = ((i, _media_error(m, rules)) for i, m in enumerate(post.get("media") or [], 1))
    return [f"{label}: 미디어 {i} {e}" for i, e in found if e]


def load(m: str, index: int, label: str, rules: Mapping[str, Rule]) -> Blob:
    """로컬 파일 또는 https URL 을 읽는다. 파일명은 형식에 맞춘 중립적인 이름."""
    what = f"{label} 미디어 {index + 1}"
    data = (rest.request("GET", m, label=f"{what} 내려받기", timeout=300, retries=2).body if is_url(m)
            else Path(m).read_bytes())
    mime = sniff(data[:32])
    err = blob_error(mime, len(data), rules)
    if err:
        raise ChannelError(f"{what}: {err}")
    return Blob(f"media_{index}{_EXT.get(mime, '')}", data, mime)


def image_size(source: str | bytes) -> Optional[tuple]:
    """(가로, 세로). EXIF 회전을 반영한다. 읽지 못하면 None."""
    from PIL import Image
    try:
        with Image.open(io.BytesIO(source) if isinstance(source, bytes) else source) as im:
            w, h = im.size
            return (h, w) if im.getexif().get(274) in (5, 6, 7, 8) else (w, h)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def video_size(data: bytes) -> Optional[tuple]:
    """ffmpeg 가 회전을 적용한 뒤의 (가로, 세로). 읽지 못하면 None."""
    import imageio_ffmpeg
    with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
        f.write(data)
        f.flush()
        try:
            frames = imageio_ffmpeg.read_frames(f.name)
            try:
                return tuple(next(frames)["size"])
            finally:
                frames.close()
        except Exception:  # noqa: BLE001 - 비율은 선택 정보라 실패해도 게시를 막지 않는다
            return None


def blob_size(b: Blob) -> Optional[tuple]:
    return {"image": image_size, "video": video_size}[b.kind](b.data)


# ---------------------------------------------------------------- 설정과 응답

def setting(env: Env, name: str, pattern: str = r"[!-~]+", hint: str = "공백이나 제어 문자가 있음") -> str:
    """형식을 확인한 설정값. 잘못된 값이 URL·헤더로 가면 표준 라이브러리 예외 문구에 토큰이 실리므로 먼저 막는다."""
    value = (env.get(name) or "").strip()
    if not re.fullmatch(pattern, value, re.ASCII):
        raise ChannelError(f"{name} 형식 오류: {hint if value else '값이 없음'}")
    return value


def parsed(r: rest.Response, label: str, *, need: tuple = (), final: bool = False) -> Any:
    """JSON 응답. final 이면 2xx 인데 해석할 수 없는 응답을 AmbiguousPublish 로 올린다."""
    kind = AmbiguousPublish if final and r.status < 300 else ChannelError
    try:
        data = r.json()
    except ValueError:
        raise kind(f"{label}: JSON 이 아닌 응답 (HTTP {r.status})", status=r.status) from None
    missing = [k for k in need if not isinstance(data, dict) or not data.get(k)]
    if missing:
        raise kind(f"{label}: 응답에 {', '.join(missing)} 없음", status=r.status)
    return data
