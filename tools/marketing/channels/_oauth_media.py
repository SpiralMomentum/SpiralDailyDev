"""OAuth 채널용 로컬 미디어 검사와 본문 조립. 파일은 읽기만 한다."""
from __future__ import annotations

import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

from common.hosting import is_url
from hub.contract import ChannelError

MB = 1024 * 1024
IMAGE_MIME = {"JPEG": "image/jpeg", "PNG": "image/png", "GIF": "image/gif", "WEBP": "image/webp"}
VIDEO_MIME = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}


def compose(*parts: str) -> str:
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


def hashtags(tags: Iterable[str]) -> str:
    """공백은 해시태그를 끊으므로 없앤다."""
    clean = ("".join(str(t).split()).lstrip("#") for t in tags or ())
    return " ".join(f"#{t}" for t in clean if t)


def image_info(path: str) -> Optional[tuple]:
    """(형식, 너비, 높이, 프레임 수). 확장자가 아니라 내용으로 판별한다. 이미지가 아니면 None."""
    from PIL import Image
    try:
        with Image.open(path) as im:
            return im.format, im.width, im.height, getattr(im, "n_frames", 1)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def video_seconds(path: str) -> Optional[float]:
    """길이(초). 영상으로 읽을 수 없으면 None."""
    import imageio_ffmpeg
    reader = imageio_ffmpeg.read_frames(path)
    try:
        return float(next(reader)["duration"])
    except Exception:  # noqa: BLE001 - 손상 파일에서 라이브러리가 여러 종류의 예외를 낸다
        return None
    finally:
        reader.close()


def image_errors(label: str, path: str, formats: Iterable[str], max_bytes: int = 0, max_pixels: int = 0) -> list:
    """한도 0 은 검사하지 않음 (문서에 한도가 없는 경우)."""
    name, formats = Path(path).name, tuple(formats)
    if is_url(path):
        return [f"{label}: 로컬 이미지 파일이 필요함 (URL 불가)"]
    info, size = image_info(path), Path(path).stat().st_size
    if info is None or info[0] not in formats:
        return [f"{label}: {name} 은 지원하지 않는 이미지 형식 (가능: {', '.join(formats)})"]
    return [e for e in (
        max_bytes and size > max_bytes and f"{label}: {name} {size / MB:.1f}MB > {max_bytes / MB:.0f}MB",
        max_pixels and info[1] * info[2] >= max_pixels and f"{label}: {name} 픽셀 수가 {max_pixels:,} 이상",
    ) if e]


def video_errors(label: str, path: str, suffixes: Iterable[str], max_bytes: int, seconds: tuple = (0, 0),
                 min_bytes: int = 1) -> list:
    """seconds: (최소, 최대). 최대 0 은 길이를 검사하지 않음."""
    p, suffixes = Path(path), tuple(suffixes)
    if is_url(path):
        return [f"{label}: 로컬 영상 파일이 필요함 (URL 불가)"]
    if p.suffix.lower() not in suffixes:
        return [f"{label}: 영상 형식 {p.suffix or '없음'} 불가 (가능: {', '.join(suffixes)})"]
    size, (lo, hi) = p.stat().st_size, seconds
    if not min_bytes <= size <= max_bytes:
        return [f"{label}: 영상 {size / MB:.2f}MB 는 허용 범위 {min_bytes / MB:.2f}~{max_bytes / MB:.0f}MB 밖"]
    sec = video_seconds(path) if hi else None
    return [e for e in (
        hi and sec is None and f"{label}: 영상 파일을 읽을 수 없음 ({p.name})",
        hi and sec is not None and not lo <= sec <= hi and f"{label}: 영상 {sec:.1f}초 는 허용 범위 {lo}~{hi}초 밖",
    ) if e]


def read_range(path: str, start: int, size: int) -> bytes:
    with open(path, "rb") as f:
        f.seek(start)
        return f.read(size)


def trusted(url: str, domains: Iterable[str], label: str) -> str:
    """응답으로 받은 업로드 URL 을 쓰기 전에 https 와 도메인을 확인한다 (토큰·파일이 엉뚱한 곳으로 가지 않게)."""
    u = urllib.parse.urlsplit(url or "")
    host = u.hostname or ""
    if u.scheme != "https" or not any(host == d or host.endswith("." + d) for d in domains):
        raise ChannelError(f"{label}: 예상하지 못한 업로드 주소")
    return url


def wait_ready(fetch: Callable[[], tuple], label: str, *, timeout: float = 600,
               sleep: Callable[[float], None] = time.sleep) -> Any:
    """fetch() -> (상태, 다음 확인까지 초). 상태가 done 이면 끝, failed 면 오류. 게시 전 단계에서만 쓴다."""
    waited = 0.0
    while True:
        state, delay = fetch()
        if state == "done":
            return None
        if state == "failed":
            raise ChannelError(f"{label}: 미디어 처리 실패")
        if waited >= timeout:
            raise ChannelError(f"{label}: 미디어 처리가 {timeout:.0f}초 안에 끝나지 않음", transient=True)
        delay = min(max(float(delay or 0), 1), 30)
        sleep(delay)
        waited += delay


def option(post: Mapping[str, Any], key: str, default: Any = None) -> Any:
    return (post.get("options") or {}).get(key, default)
