"""화면을 담는 기기를 그린다. 특정 제품의 세부(카메라 자리, 버튼)가 없는 일반 기기다.

배치(Placement)는 tools/marketing 의 계산을 그대로 쓴다. 기기의 윗선이 배치의 윗선이고, 옆 테두리는 바깥에 붙는다.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Callable, Mapping, Sequence

from PIL import Image, ImageDraw, ImageFilter, ImageStat

from marketing_auto.premium import lift as lifting
from template.fonts import load_font
from template.layers import (
    Ctx, _clip_for_composite, hex_to_rgb, plan_for_slide, resolve_boxes, screen_entry, screen_names,
    shot_focus_fn, shot_limit_fn, shot_trim_fn,
)
from template.layout import Placement
from template.perspective import perspective_coeffs, rotation

AA = 4              # 모서리를 4배로 그려 줄인다
PAD_TOP = 24        # 화면 위쪽의 빈 띠 (px). 둥근 모서리에 글자가 닿지 않게 한다
REACH = 1.32        # 3D 기기를 보이는 높이의 몇 배까지 그리는가 (아래쪽이 캔버스 밖으로 나가게)
CAMERA = 3.0
LIGHT = (-0.45, -0.75, 0.48)   # 왼쪽 위 앞에서 오는 빛
Shadow = tuple[float, float, float, float]   # 가로, 세로, 번짐(px), 세기


def smooth_mask(size: tuple[int, int], radius: int, bottom: bool = True) -> Image.Image:
    """계단이 보이지 않는 둥근 사각형 마스크. bottom=False 면 아래 모서리는 각지게."""
    w, h = size
    big = Image.new("L", (w * AA, h * AA), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * AA - 1, h * AA - 1), radius * AA, fill=255,
                                          corners=(True, True, bottom, bottom))
    return big.resize(size, Image.LANCZOS)


def cast(canvas: Image.Image, item: Image.Image, at: tuple[int, int], color: str, shadows: Sequence[Shadow]) -> Image.Image:
    """알파 모양대로 그림자를 깔고 item 을 올린 새 캔버스(RGBA)."""
    out = canvas.copy()
    alpha = item.getchannel("A")
    for dx, dy, blur, strength in shadows:
        pad = int(blur * 2.5) + 4
        mask = Image.new("L", (item.width + 2 * pad, item.height + 2 * pad), 0)
        mask.paste(alpha, (pad, pad))
        mask = mask.filter(ImageFilter.GaussianBlur(blur)).point(lambda v, s=strength: round(v * s))
        layer = Image.new("RGBA", mask.size, (*hex_to_rgb(color), 0))
        layer.putalpha(mask)
        out.alpha_composite(*_clip_for_composite(layer, (round(at[0] + dx - pad), round(at[1] + dy - pad)), out.size))
    out.alpha_composite(*_clip_for_composite(item, at, out.size))
    return out


def _ground(img: Image.Image) -> tuple[int, int, int]:
    """맨 윗줄의 바탕색."""
    return tuple(round(v) for v in ImageStat.Stat(img.crop((0, 0, img.width, 2))).median)


def screen_face(shot: Image.Image, box: tuple[int, int, int, int], scale: float, height: int, pad_top: int) -> Image.Image:
    """크롭을 화면 크기로 키우고, height 까지 모자란 아래쪽은 스크린샷의 이어지는 부분(끝이면 마지막 줄)으로 채운다."""
    x0, y0, x1, _ = box
    width = round((x1 - x0) * scale)
    end = min(shot.height, y0 + math.ceil((height - pad_top) / scale))
    body = shot.crop((x0, y0, x1, end)).resize((width, max(1, round((end - y0) * scale))), Image.LANCZOS)
    face = Image.new("RGB", (width, height))
    face.paste(body.crop((0, 0, width, 1)).resize((width, max(1, pad_top))), (0, 0))
    face.paste(body.crop((0, body.height - 1, width, body.height)).resize((width, height)), (0, pad_top))
    face.paste(body, (0, pad_top))
    return face


def framed(face: Image.Image, bezel: int, radius: int, color: str, edge: str, open_bottom: bool) -> Image.Image:
    """얇은 테두리를 두른 기기 정면 (RGBA). open_bottom 이면 아래 테두리와 모서리를 그리지 않는다."""
    w, h = face.width + 2 * bezel, face.height + bezel * (1 if open_bottom else 2)
    body = Image.new("RGBA", (w, h), (*hex_to_rgb(edge), 255))
    line = 2 if bezel > 4 else 0
    inner = (w - 2 * line, h - line * (1 if open_bottom else 2))
    body.paste(Image.new("RGB", inner, hex_to_rgb(color)), (line, line), smooth_mask(inner, radius - line, not open_bottom))
    body.paste(face, (bezel, bezel), smooth_mask(face.size, max(2, radius - bezel), not open_bottom))
    body.putalpha(smooth_mask((w, h), radius, not open_bottom))
    return body


# ---------- 평면 기기 ----------

def _front(canvas: Image.Image, shot: Image.Image, path: Path, box, plan: Placement, look: Mapping, t: Mapping,
           behind: bool = False) -> Image.Image:
    bezel, pad = look["bezel"], look.get("pad_top", PAD_TOP)
    bleeds = plan.pos[1] + plan.size[1] >= canvas.height * 0.75
    height = (canvas.height - plan.pos[1] + 40 if bleeds else plan.size[1]) + pad
    scale = plan.size[0] / (box[2] - box[0])
    face = screen_face(shot, box, scale, height, pad)
    part = lifting.pick(str(path), box) if look.get("lift") else None
    if part:                # 들어 올린 자리는 비워 같은 내용이 두 번 보이지 않게 한다
        y0, y1 = (round((y - box[1]) * scale) + pad for y in (part[1], part[3]))
        x0, x1 = (round((x - box[0]) * scale) for x in (part[0], part[2]))
        face.paste(_ground(shot.crop(part)), (x0, y0, x1, y1))
    if part or behind:      # 앞에 놓인 것이 먼저 보이게 뒤 화면을 누른다
        face = Image.blend(face, Image.new("RGB", face.size, hex_to_rgb(t["shadow"])), look["dim"])
    item = framed(face, bezel, look["radius"], look.get("frame") or t[look["frame_tone"]], look.get("edge") or t[look["edge_tone"]], bleeds)
    out = cast(canvas, item, (plan.pos[0] - bezel, plan.pos[1]), t["shadow"], look["shadows"])
    return _lifted(out, shot, path, box, part, plan, look, t) if part else out


def settle(y: int, height: int, limits: tuple[int, int], clear: Callable[[int], bool]) -> int:
    """카드의 위아래 끝이 뒤 화면의 글자를 가로지르지 않는, y 에서 가장 가까운 자리."""
    spots = sorted(range(limits[0], max(limits) + 1), key=lambda v: abs(v - y))
    near = [v for v in spots if abs(v - y) <= 130]
    return min(near, key=lambda v: 2 - clear(v) - clear(v + height), default=spots[0])


def _lifted(canvas: Image.Image, shot: Image.Image, path: Path, box, part: tuple[int, int, int, int], plan: Placement,
            look: Mapping, t: Mapping) -> Image.Image:
    """고른 덩어리를 제자리 근처에서 키워 기기 앞으로 꺼낸다."""
    scale, (x0, y0, x1, y1), side, pad = plan.size[0] / (box[2] - box[0]), part, 20, 10
    grow = scale * min(look["lift_max"], (canvas.width - 2 * (46 + side)) / ((x1 - x0) * scale))
    w, h = round((x1 - x0) * grow), round((y1 - y0) * grow)
    content = shot.crop(part).resize((w, h), Image.LANCZOS)
    card = Image.new("RGB", (w + 2 * side, h + 2 * pad), _ground(content))
    card.paste(content, (side, pad))
    item = card.convert("RGBA")
    item.putalpha(smooth_mask(card.size, 34))
    top = plan.pos[1] + look["bezel"] + PAD_TOP
    rows = lifting.quiet_rows(str(path), (box[0], box[1], box[2], shot.height))

    def clear(y: int) -> bool:
        near = [round((v - top) / scale) for v in range(y - 5, y + 6, 2)]
        return all(not 0 <= r < len(rows) or rows[r] or y0 <= box[1] + r < y1 for r in near)
    y = settle(round(top + ((y0 + y1) / 2 - box[1]) * scale - item.height / 2), item.height,
               (plan.pos[1] + 50, canvas.height - item.height - 44), clear)
    return cast(canvas, item, (round(canvas.width / 2 - item.width / 2), y), t["shadow"], look["lift_shadows"])


# ---------- 두께가 있는 3D 기기 ----------

def _project(points: Sequence[tuple[float, float, float]], rot, dist: float) -> list[tuple[float, float]]:
    def one(p):
        x, y, z = (sum(rot[i][k] * p[k] for k in range(3)) for i in range(3))
        return x * dist / (dist - z), y * dist / (dist - z)
    return [one(p) for p in points]


def outline(w: float, h: float, r: float, steps: int = 14) -> list[tuple[float, float, float, float]]:
    """둥근 사각형 둘레의 (x, y, 바깥 방향 x, y). 중심이 원점."""
    corners = ((w / 2 - r, -h / 2 + r, -90), (w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180))
    angles = [(cx, cy, math.radians(a + 90 * k / steps)) for cx, cy, a in corners for k in range(steps + 1)]
    return [(cx + r * math.cos(a), cy + r * math.sin(a), math.cos(a), math.sin(a)) for cx, cy, a in angles]


def _shade(dark: str, light: str, k: float) -> tuple[int, int, int]:
    k = max(0.0, min(1.0, k))
    return tuple(round(a + (b - a) * k) for a, b in zip(hex_to_rgb(dark), hex_to_rgb(light)))


def slab(front: Image.Image, radius: int, depth: int, pose: tuple[float, float, float], side: tuple[str, str]) -> tuple[Image.Image, tuple[float, float]]:
    """정면 그림(RGBA)에 두께를 붙여 회전한 기기. (그림, 투영 상자의 왼쪽 위가 원점에서 떨어진 거리)."""
    ss = 2
    w, h = front.width, front.height
    yaw, pitch, roll = pose
    rot, dist = rotation(yaw, pitch, roll), CAMERA * max(w, h)
    ring = outline(w, h, radius)
    near = _project([(x, y, 0) for x, y, _, _ in ring], rot, dist)
    far = _project([(x, y, -depth) for x, y, _, _ in ring], rot, dist)
    left, top = min(p[0] for p in near + far) - 2, min(p[1] for p in near + far) - 2
    right, bottom = max(p[0] for p in near + far) + 2, max(p[1] for p in near + far) + 2
    put = lambda p: ((p[0] - left) * ss, (p[1] - top) * ss)  # noqa: E731
    size = (math.ceil((right - left) * ss), math.ceil((bottom - top) * ss))
    body = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(body)
    d.polygon([put(p) for p in far], fill=(*hex_to_rgb(side[0]), 255))
    for i, (_, _, nx, ny) in enumerate(ring):
        j = (i + 1) % len(ring)
        normal = [rot[k][0] * nx + rot[k][1] * ny for k in range(3)]
        lit = 0.42 + 0.62 * sum(a * b for a, b in zip(normal, LIGHT))
        d.polygon([put(near[i]), put(near[j]), put(far[j]), put(far[i])], fill=(*_shade(*side, lit), 255))
    corners = [put(p) for p in _project([(-w / 2, -h / 2, 0), (w / 2, -h / 2, 0), (w / 2, h / 2, 0), (-w / 2, h / 2, 0)], rot, dist)]
    big = front.resize((w * ss, h * ss), Image.LANCZOS)
    coeffs = perspective_coeffs(corners, [(0, 0), (w * ss, 0), (w * ss, h * ss), (0, h * ss)])
    body.alpha_composite(big.transform(size, Image.PERSPECTIVE, coeffs, Image.BICUBIC))
    return body.resize((size[0] // ss, size[1] // ss), Image.LANCZOS), (left, top)


def sheen(front: Image.Image, strength: float) -> Image.Image:
    """유리에 비친 빛. 왼쪽 위가 밝고 가운데로 가며 사라진다."""
    w, h = front.size
    small = Image.new("L", (64, 64))
    small.putdata([round(255 * strength * max(0.0, 1 - (x + y) / 64) ** 1.6) for y in range(64) for x in range(64)])
    glass = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    glass.putalpha(small.resize((w, h), Image.BICUBIC))
    return Image.composite(Image.alpha_composite(front, glass), front, front.getchannel("A"))


def _posed(canvas: Image.Image, shot: Image.Image, box, plan: Placement, look: Mapping, t: Mapping) -> Image.Image:
    bezel = look["bezel"]
    height = round((canvas.height - plan.pos[1]) * REACH)
    face = screen_face(shot, box, plan.size[0] / (box[2] - box[0]), height, PAD_TOP)
    front = sheen(framed(face, bezel, look["radius"], look["frame"], look["edge"], False), look["sheen"])
    item, _ = slab(front, look["radius"], look["depth"], (plan.yaw, plan.pitch, plan.tilt), look["side"])
    # 회전해도 캡션을 덮지 않게 투영된 윗점을 배치 계산의 위치에 맞춘다
    at = (round(plan.pos[0] + plan.size[0] / 2 - item.width / 2), plan.pos[1])
    return cast(canvas, item, at, t["shadow"], look["shadows"])


# ---------- 레이어 ----------

def _placed(canvas: Image.Image, layer: Mapping, slide: Mapping, ctx: Ctx) -> list:
    """한 장에 놓일 (스크린샷 경로, 크롭, 배치)."""
    sizes = [Image.open(p).size for p in ctx.shots]
    args = (canvas.size, layer, slide, ctx.screens, ctx.layout, sizes, shot_limit_fn(ctx.shots),
            shot_trim_fn(ctx.shots, layer["card_style"]["bg"]), shot_focus_fn(ctx.shots))
    paths = [ctx.shots[screen_entry(ctx.screens, n)["shot"]] for n in screen_names(slide)]
    return list(zip(paths, resolve_boxes(*args), plan_for_slide(*args)))


def _numeral(canvas: Image.Image, look: Mapping, ctx: Ctx, top: int, t: Mapping) -> Image.Image:
    """화면 왼쪽 여백에 놓는 큰 숫자."""
    out = canvas.copy()
    ImageDraw.Draw(out).text((look["numeral_x"], top + 22), str(ctx.index + 1), font=load_font(look["numeral_font"], 300, look["numeral"]),
                             fill=(*hex_to_rgb(t["numeral"]), 255), anchor="lt")
    return out


def render(canvas: Image.Image, layer: Mapping, ctx: Ctx) -> Image.Image:
    look, t = layer["look"], layer["look"]["tones"]
    if look.get("web"):
        from marketing_auto.web import browser      # browser 가 이 모듈의 그리기 함수를 쓰므로 여기서 부른다
        return browser.render(canvas, layer, ctx)
    out = canvas.convert("RGBA")
    placed = _placed(canvas, layer, ctx.slide, ctx)
    if look.get("numeral") and placed:
        out = _numeral(out, look, ctx, placed[-1][2].pos[1], t)
    for i, (path, box, plan) in enumerate(placed):
        behind = layer.get("arrange") == "stack" and i < len(placed) - 1
        shot = Image.open(path).convert("RGB")
        out = (_posed(out, shot, box, plan, look, t) if look.get("depth") else _front(out, shot, path, box, plan, look, t, behind))
    return out.convert("RGB")
