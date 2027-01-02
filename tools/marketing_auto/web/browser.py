"""브라우저 창과 휴대폰을 그린다. 특정 브라우저의 로고나 단추 모양은 쓰지 않는다.

배치는 이 파일이 정한다 (PC 화면은 가로라서 세로 화면을 전제로 한 tools/marketing 의 배치와 검사가 맞지 않는다).
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Mapping

from PIL import Image, ImageChops, ImageDraw

from marketing_auto.premium.device import PAD_TOP, cast, framed, slab, smooth_mask
from marketing_auto.premium.styles import SANS
from marketing_auto.web.sites import pc_shot
from template.fonts import load_font
from template.layers import Ctx, hex_to_rgb, screen_entry, screen_names

BAR_H = 56                # 창 윗줄 높이 (창 폭 1000px 기준)
PHONE_BEZEL, PHONE_RADIUS = 9, 46
INK_LEVEL = 24            # 바탕과 이만큼 다르면 내용으로 본다
HIDDEN_MAX_PCT = 20       # 휴대폰이 PC 내용을 이보다 많이 가리면 경고
TALL = 1.5                # 캔버스 세로/가로가 이보다 크면 9:16


@dataclass(frozen=True)
class Spot:
    x: int
    y: int
    w: int


@dataclass(frozen=True)
class Layout:
    window: Spot
    phone: Spot | None


def layout(size: tuple[int, int], kind: str, index: int) -> Layout:
    """창과 휴대폰의 자리. 두 기기를 함께 두는 배치는 장마다 좌우를 바꾼다."""
    w, h = size
    right = index % 2 == 0
    if h / w > TALL:
        if kind == "duo":
            return Layout(Spot(40, 610, 1000), Spot(w - 44 - 296 if right else 44, 1236, 296))
        return Layout(Spot(40 if kind == "window" else 75, 600, 1000 if kind == "window" else 930), Spot((w - 290) // 2, 1300, 290))
    if kind == "duo":
        return Layout(Spot(44 if right else w - 44 - 890, 438, 890), Spot(w - 44 - 226 if right else 44, 590, 226))
    return Layout(Spot(60, 438, 960) if kind == "window" else Spot(95, 446, 890), None)


def window(page: Image.Image, width: int, address: str, look: Mapping) -> Image.Image:
    """주소창이 있는 브라우저 창 (RGBA)."""
    k = width / 1000
    bar = round(BAR_H * k)
    body = page.convert("RGB").resize((width, round(page.height * width / page.width)), Image.LANCZOS)
    out = Image.new("RGB", (width, bar + body.height), hex_to_rgb(look["bar"]))
    out.paste(body, (0, bar))
    d = ImageDraw.Draw(out)
    dot, mid = 7 * k, bar / 2
    for i in range(3):
        cx = (30 + 25 * i) * k
        d.ellipse((cx - dot, mid - dot, cx + dot, mid + dot), fill=hex_to_rgb(look["edge"]))
    pill = (round(440 * k), round(34 * k))
    at = (round((width - pill[0]) / 2), round(mid - pill[1] / 2))
    out.paste(hex_to_rgb(look["pill"]), at, smooth_mask(pill, pill[1] // 2))
    d.text((width / 2, mid), address, font=load_font(SANS, 500, round(20 * k)), fill=hex_to_rgb(look["pill_ink"]), anchor="mm")
    d.line((0, bar - 1, width, bar - 1), fill=hex_to_rgb(look["edge"]))
    item = out.convert("RGBA")
    item.putalpha(smooth_mask(out.size, look["radius"]))
    return item


def phone(shot: Image.Image, width: int, look: Mapping) -> Image.Image:
    inner = width - 2 * PHONE_BEZEL
    pad = round(PAD_TOP * inner / 400)
    body = shot.convert("RGB").resize((inner, round(shot.height * inner / shot.width)), Image.LANCZOS)
    face = Image.new("RGB", (inner, body.height + pad), body.getpixel((2, 2)))
    face.paste(body, (0, pad))
    return framed(face, PHONE_BEZEL, PHONE_RADIUS, look["phone_frame"], look["phone_edge"], False)


def _mobile_path(slide: Mapping, screens: Mapping, shots) -> Path:
    return Path(shots[screen_entry(screens, screen_names(slide)[-1])["shot"]])


def render(canvas: Image.Image, layer: Mapping, ctx: Ctx) -> Image.Image:
    look, t = layer["look"], layer["look"]["tones"]
    mobile = _mobile_path(ctx.slide, ctx.screens, ctx.shots)
    spots = layout(canvas.size, look["web"], ctx.index)
    out = canvas.convert("RGBA")
    item, at = window(Image.open(pc_shot(mobile)), spots.window.w, look["address"], look), (spots.window.x, spots.window.y)
    if look.get("depth"):
        item, _ = slab(item, look["radius"], look["depth"], look["poses"][ctx.index % len(look["poses"])], look["side"])
        at = (round(spots.window.x + (spots.window.w - item.width) / 2), spots.window.y)
    out = cast(out, item, at, t["shadow"], look["shadows"])
    if spots.phone:
        out = cast(out, phone(Image.open(mobile), spots.phone.w, look), (spots.phone.x, spots.phone.y), t["shadow"], look["shadows"])
    return out.convert("RGB")


@lru_cache(maxsize=64)
def _content(path: str) -> Image.Image:
    """페이지 바탕과 다른 점 (1/4 크기)."""
    page = Image.open(path).convert("RGB")
    page = page.resize((page.width // 4, page.height // 4))
    diff = ImageChops.difference(page, Image.new("RGB", page.size, page.getpixel((1, page.height - 2))))
    r, g, b = diff.split()
    return ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 if v > INK_LEVEL else 0)


def hidden_pct(pc: Path, size: tuple[int, int], spots: Layout) -> float:
    """휴대폰에 가려지는 PC 내용의 비율 (%)."""
    if not spots.phone:
        return 0.0
    ink, k = _content(str(pc)), spots.window.w / _content(str(pc)).width
    top = spots.window.y + round(BAR_H * spots.window.w / 1000)
    x0, x1 = ((v - spots.window.x) / k for v in (spots.phone.x, spots.phone.x + spots.phone.w))
    box = tuple(round(v) for v in (max(0, x0), max(0, (spots.phone.y - top) / k), min(ink.width, x1), ink.height))
    if box[0] >= box[2] or box[1] >= box[3]:
        return 0.0
    total = ink.histogram()[255]
    return round(ink.crop(box).histogram()[255] / max(1, total) * 100, 1)


def web_layer(preset: Mapping) -> Mapping | None:
    return next((l for l in preset["layers"] if l["type"] == "screen" and (l.get("look") or {}).get("web")), None)


def measure(preset: Mapping, index: int, shots) -> dict:
    """PC 화면 스타일에서만 보는 지표와 경고."""
    canvas, slide = preset["canvas"], preset["slides"][index]
    size = (int(canvas["width_px"]), int(canvas["height_px"]))
    pc = pc_shot(_mobile_path(slide, preset["screens"], shots))
    hidden = hidden_pct(pc, size, layout(size, web_layer(preset)["look"]["web"], index))
    return {"metrics": {"pc_hidden_pct": hidden},
            "warnings": [f"PC 화면 가림 {hidden}% > 상한 {HIDDEN_MAX_PCT}%"] if hidden > HIDDEN_MAX_PCT else []}
