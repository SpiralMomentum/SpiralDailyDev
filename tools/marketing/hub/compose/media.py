"""소재 고르기와 규격 맞추기. 자르지 않고 여백을 채운다.

원천 순서: --media-dir > ../marketing_auto/out/<app>/after (경고 없는 조합) > 기존 템플릿 렌더러.
tools/marketing/out/variations 는 파일 이름에 앱이 없어 어느 앱 것인지 알 수 없으므로 쓰지 않는다 (영상은 이름에 앱이 있어 쓴다).
TikTok 은 로고·홍보 문구 오버레이 금지라 앱 화면만으로 따로 만든다.
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from typing import Callable, Iterator, Mapping, Optional, Sequence

import yaml
from PIL import Image, ImageFilter, ImageOps

from common.envfile import MARKETING_DIR
from hub.compose.text import tone_errors
from hub.contract import Channel, ChannelError
from marketing_auto.bridge import OUT_DIR as AUTO_OUT, WORK_DIR as AUTO_WORK
from render_and_validate import FFMPEG, IMAGE_SPECS, VIDEO_SPECS, probe
from template.render import measure_slide, render_to_files, save_image
from template.video import FPS, encode, render_video
from variations import STYLES, default_copy, load_copy, shots_of, style_preset
from video import vertical

ASSETS = MARKETING_DIR / "assets"
MAX_IMAGES = 4
BUSY_EDGE = 80                 # 가장자리가 이보다 복잡하면(글자가 걸침) 늘이지 않는다. 우리 설정
IMAGE_EXT, VIDEO_EXT = (".jpg", ".jpeg", ".png"), (".mp4", ".mov")
CLEAN_ONLY = frozenset({"tiktok"})
VIDEO_SPEC = VIDEO_SPECS["shorts_reels_tiktok_9x16"]
CHANNEL_SPECS: Mapping[str, str] = {"instagram": "instagram_feed_4x5", "threads": "threads_4x5", "x": "x_16x9",
                                    "facebook": "facebook_photo", "linkedin": "linkedin_1x1", "pinterest": "pinterest_2x3",
                                    "bluesky": "bluesky_4x5"}
CHANNEL_SIZES: Mapping[str, tuple] = {"producthunt": (1270, 760)}   # 공식 권장 크기 (channels/manual.py 의 문서)
ASPECTS: Mapping[str, tuple] = {"4x5": (1080, 1350), "1x1": (1080, 1080), "9x16": (1080, 1920), "16x9": (1600, 900), "2x3": (1000, 1500)}
RENDER_HEIGHT: Mapping[str, int] = {"4x5": 1350, "2x3": 1620, "9x16": 1920}   # 폭 1080 기준. 가로형은 1:1 로 그려 좌우를 채운다
RENDER_STYLES = ("screen_crop", "screen_dark", "left_tilt", "paper_grid", "cover_3d", "big_card", "center_flat", "stack_tilt")
TYPE_ORDER: Mapping[str, tuple] = {"9x16": ("video", "carousel", "image", "article", "text")}
DEFAULT_ORDER = ("carousel", "image", "article", "video", "text")


@dataclass(frozen=True)
class Media:
    type: str
    files: tuple = ()
    origin: str = ""           # media_dir | existing | rendered | none
    warnings: tuple = ()


# ---------------------------------------------------------------- 순수 함수

def image_spec(ch: Channel) -> tuple:
    """(크기, 최대 바이트)."""
    size = CHANNEL_SIZES.get(ch.id) or ASPECTS.get(ch.default_aspect, ASPECTS["4x5"])
    spec = IMAGE_SPECS.get(CHANNEL_SPECS.get(ch.id, ""))
    same = spec and abs(spec["size"][0] / spec["size"][1] - size[0] / size[1]) < 0.01
    return (spec["size"] if same else size), (spec["max_bytes"] if spec else 5 * 1024 ** 2)


def pick_type(ch: Channel) -> str:
    return next((t for t in TYPE_ORDER.get(ch.default_aspect, DEFAULT_ORDER) if t in ch.types), next(iter(ch.types)))


def wanted_images(ch: Channel, kind: str) -> int:
    """API 글 채널(Dev.to 등)은 로컬 이미지를 받지 못할 수 있어 최소 개수만 넣는다."""
    lo, hi = ch.types[kind]
    return lo if kind == "text" or (kind == "article" and not ch.manual) else max(lo, min(MAX_IMAGES, hi))


def _changes(line: Image.Image) -> int:
    """한 줄의 복잡도. 단색이면 0, 그림자처럼 완만하면 1, 밝기가 크게 바뀔 때마다 늘어난다."""
    px = list(line.convert("L").tobytes())
    return 0 if max(px) - min(px) <= 8 else 1 + sum(abs(a - b) > 16 for a, b in zip(px, px[4:]))


def _pad_vertical(img: Image.Image, h: int) -> Image.Image:
    """위아래 여백. 단색인 쪽에 몰아 넣고, 양쪽 다 단순하면 가장자리를 늘이고, 아니면 흐린 확대 배경을 쓴다."""
    w, extra = img.width, h - img.height
    edges = (img.crop((0, 0, w, 1)), img.crop((0, img.height - 1, w, img.height)))
    top, bottom = map(_changes, edges)
    flat = (top == 0, bottom == 0)
    upper = {(True, False): extra, (False, True): 0}.get(flat, extra // 2)
    if not any(flat) and max(top, bottom) > BUSY_EDGE:
        out = ImageOps.fit(img, (w, h)).filter(ImageFilter.GaussianBlur(40))
    else:
        out = Image.new("RGB", (w, h))
        for edge, y, size in ((edges[0], 0, upper), (edges[1], upper + img.height, extra - upper)):
            if size:
                out.paste(edge.resize((w, size)), (0, y))
    out.paste(img, (0, upper))
    return out


def fit_canvas(img: Image.Image, size: tuple) -> Image.Image:
    """비율을 지켜 줄이거나 키우고 남는 곳을 채운다. 내용은 잘리지 않는다."""
    w, h = size
    rgba = img.convert("RGBA")
    flat = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
    k = min(w / flat.width, h / flat.height)
    small = flat.resize((min(w, round(flat.width * k)), min(h, round(flat.height * k))), Image.LANCZOS)
    tall = _pad_vertical(small, h) if small.height < h else small
    if tall.width == w:
        return tall
    return _pad_vertical(tall.transpose(Image.Transpose.ROTATE_90), w).transpose(Image.Transpose.ROTATE_270)


def voice_clean(slides: Sequence[Mapping]) -> bool:
    """이미지 속 문구도 해요체인지. 예전 생성물에는 '입력해', '두 개다' 가 섞여 있다."""
    return not any(tone_errors(str(s.get(k) or "").replace("[[", "").replace("]]", ""), strict=False)
                   for s in slides for k in ("headline", "body"))


# ---------------------------------------------------------------- 기존 결과 읽기

def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def clean_voices(app_id: str, work: Path) -> frozenset:
    path = work / app_id / "copy.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else {}
    redone = doc.get("regenerated") or {}
    return frozenset(v for v, s in (doc.get("voices") or {}).items() if voice_clean(s) and voice_clean(redone.get(v) or ()))


def existing_images(app_id: str, out: Path = AUTO_OUT, work: Path = AUTO_WORK) -> tuple:
    """경고 없고 문구 말투가 맞는 1:1 조합의 파일 묶음들."""
    after, good = out / app_id / "after", clean_voices(app_id, work)
    combos = (c for c in _json(after / "run.json").get("combos", ()) if c.get("aspect") == "1:1" and not any(c["warnings"]))
    sets = (tuple(after / f for f in c["files"]) for c in combos if c["id"].split("_")[0] in good)
    return tuple(s for s in sets if s and all(f.is_file() for f in s))


def existing_videos(app_id: str, out: Path = AUTO_OUT, work: Path = AUTO_WORK, own: Path = MARKETING_DIR / "out") -> tuple:
    after, good = out / app_id / "after", clean_voices(app_id, work)
    auto = (after / v for v in _json(after / "run.json").get("videos", ()) if v.split("_")[0] in good)
    return tuple(p for p in chain(auto, sorted((own / "video").glob(f"video_{app_id}_*.mp4"))) if p.is_file())


def user_media(folder: Optional[Path]) -> tuple:
    """(이미지들, 영상들) 이름순."""
    if folder is None:
        return (), ()
    if not folder.is_dir():
        raise ValueError(f"--media-dir 폴더가 없음: {folder}")
    files = sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith("."))
    found = tuple(tuple(p for p in files if p.suffix.lower() in ext) for ext in (IMAGE_EXT, VIDEO_EXT))
    if not any(found):
        raise ValueError(f"--media-dir 에 이미지나 영상이 없음: {folder}")
    return found


# ---------------------------------------------------------------- 만들기

def _preset(app: Mapping, turn: int, height: int) -> dict:
    """사람이 쓴 카피(copy/<app>.yaml)와 스타일을 돌려 가며 경고 없는 조합을 고른다."""
    voices = [(v, s) for v, s in load_copy(default_copy(app), app["screens"]).items() if not v.startswith("legacy_")]
    combos = [(v, s, st) for st in RENDER_STYLES for v, s in voices]
    shots = shots_of(app)

    def build(combo: tuple) -> dict:
        v, slides, st = combo
        p = style_preset(f"{v}_{st}", slides, app, STYLES[st])
        return vertical(p) if height == 1920 else {**p, "canvas": {**p["canvas"], "height_px": height}}
    order = [build(combos[(turn * 5 + i) % len(combos)]) for i in range(len(combos))]
    return next((p for p in order if not any(measure_slide(p, i, shots)["warnings"] for i in range(len(p["slides"])))), order[0])


def rendered_images(app: Mapping, turn: int, aspect: str, out: Path) -> tuple:
    rows = render_to_files(_preset(app, turn, RENDER_HEIGHT.get(aspect, 1080)), shots_of(app), out, ASSETS)
    return tuple(out / r["file"] for r in rows)


def screen_images(app: Mapping, out: Path) -> tuple:
    """문구와 로고가 없는 앱 화면."""
    return tuple(shots_of(app))


def screen_video(app: Mapping, out: Path, seconds: float = 2.5, fade: float = 0.3) -> Path:
    """앱 화면만 차례로 보여 주는 영상."""
    size = VIDEO_SPEC["size"]
    pages = [fit_canvas(Image.open(p), size) for p in shots_of(app)]
    hold, mix = round((seconds - fade) * FPS), round(fade * FPS)

    def frames() -> Iterator[Image.Image]:
        for cur, nxt in zip(pages, [*pages[1:], None]):
            yield from (cur for _ in range(hold))
            yield from ((Image.blend(cur, nxt, (i + 1) / mix) if nxt else cur) for i in range(mix))
    out.parent.mkdir(parents=True, exist_ok=True)
    encode(frames(), size, out)
    return out


def finish_images(files: Sequence[Path], ch: Channel, out: Path) -> tuple:
    size, max_bytes = image_spec(ch)
    out.mkdir(parents=True, exist_ok=True)
    done = tuple(save_image(fit_canvas(Image.open(f), size), out / f"{i:02d}.jpg", "jpeg", max_bytes) for i, f in enumerate(files, 1))
    big = [p.name for p in done if p.stat().st_size > max_bytes]
    if big:
        raise ChannelError(f"{ch.label}: 이미지 용량을 {max_bytes} 바이트 이하로 줄이지 못함 ({', '.join(big)})")
    return done


def finish_video(src: Path, out: Path) -> tuple:
    """1080x1920 H.264 + AAC 로 맞춘다. 소리가 없으면 무음 트랙을 넣는다. (파일, 경고)"""
    w, h = VIDEO_SPEC["size"]
    try:
        m = probe(src)
    except TypeError as e:
        raise ChannelError(f"영상을 읽을 수 없음: {src.name}") from e
    same = (m["w"], m["h"]) == (w, h) and m["vcodec"] == "h264"
    video = ["-c:v", "copy"] if same else ["-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:-1:-1,setsar=1",
                                           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18"]
    silent = [] if m["acodec"] else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [FFMPEG, "-y", "-loglevel", "error", "-i", str(src), *silent, "-map", "0:v:0", "-map", "1:a" if silent else "0:a:0",
           *video, "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-shortest", "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise ChannelError(f"영상 변환 실패: {r.stderr[-200:]}")
    d, (lo, hi), size = m["duration"], VIDEO_SPEC["dur"], out.stat().st_size
    return out, tuple(e for e in (not lo <= d <= hi and f"영상 길이 {d:.1f}초 (공용 규격 {lo}~{hi}초)",
                                  size > VIDEO_SPEC["max_bytes"] and f"영상 용량 {size} > {VIDEO_SPEC['max_bytes']}") if e)


# ---------------------------------------------------------------- 채널별 선택

def _video_source(ch: Channel, app: Mapping, turn: int, mine: Sequence[Path], out: Path) -> tuple:
    if mine:
        return mine[0], "media_dir"
    if ch.id in CLEAN_ONLY:
        return screen_video(app, out / "raw.mp4"), "rendered"
    found = existing_videos(app["id"])
    if found:
        return found[turn % len(found)], "existing"
    return render_video(_preset(app, turn, 1920), shots_of(app), ASSETS, out / "raw.mp4"), "rendered"


def _image_source(ch: Channel, app: Mapping, turn: int, mine: Sequence[Path], out: Path) -> tuple:
    if mine:
        return mine, "media_dir"
    if ch.id in CLEAN_ONLY:
        return screen_images(app, out), "rendered"
    found = existing_images(app["id"])
    if found:
        return found[turn * 5 % len(found)], "existing"
    return rendered_images(app, turn, "1x1" if ch.id in CHANNEL_SIZES else ch.default_aspect, out / "raw"), "rendered"


def _prefer(ch: Channel, images: Sequence[Path], videos: Sequence[Path]) -> tuple:
    """(type, 경고). 사용자 폴더에 기본 type 의 파일이 없으면 있는 쪽으로 바꾼다."""
    kind = pick_type(ch)
    still = next((t for t in ("carousel", "image") if t in ch.types and len(images) >= ch.types[t][0]), None)
    if kind == "video" and images and not videos and still:
        return still, ("폴더에 영상이 없어 이미지로 만듦",)
    if kind in ("carousel", "image") and images and len(images) < ch.types[kind][0] and still:
        return still, ()
    if kind in ("carousel", "image") and videos and not images and "video" in ch.types:
        return "video", ("폴더에 이미지가 없어 영상으로 만듦",)
    return kind, ()


def select(ch: Channel, app: Mapping, turn: int, out: Path, images: Sequence[Path] = (), videos: Sequence[Path] = ()) -> Media:
    """채널 하나의 type 과 규격에 맞춘 파일."""
    kind, notes = _prefer(ch, images, videos)
    given = bool(images or videos)
    if kind == "video":
        src, origin = _video_source(ch, app, turn, videos, out)
        path, warns = finish_video(Path(src), out / "video.mp4")
        files: tuple = (path,)
    else:
        need = wanted_images(ch, kind)
        if not need:
            return Media(kind, (), "none", notes)
        src, origin = _image_source(ch, app, turn, images, out)
        if len(src) < ch.types[kind][0]:
            raise ChannelError(f"{ch.label}: 이미지 {ch.types[kind][0]}개가 필요한데 {len(src)}개뿐임")
        files, warns = finish_images(src[:need], ch, out), ()
    swap = ("폴더에 맞는 파일이 없어 기본 소재를 씀",) if given and origin != "media_dir" else ()
    overlay = ("TikTok: 폴더의 소재에 로고·워터마크·홍보 문구가 없는지 확인",) if ch.id in CLEAN_ONLY and origin == "media_dir" else ()
    return Media(kind, tuple(map(str, files)), origin, (*notes, *warns, *swap, *overlay))
