"""앱 표시, 제목, 본문을 그린다. 줄 나눔은 검사(estimate_height)와 같은 함수로 구해 잰 것과 그린 것이 같다."""
from __future__ import annotations

from typing import Mapping, Sequence

from PIL import Image, ImageDraw

from marketing_auto.premium.device import smooth_mask
from template.fonts import load_font, tokenize, wrap_tokens
from template.layers import Ctx, hex_to_rgb

Glyph = tuple[str, object, str]     # 글자, 글꼴, 색


def _advance(glyph: Glyph, tracking: float) -> float:
    return glyph[1].getlength(glyph[0]) + tracking


def line_glyphs(line: Sequence, plain, strong, color: str, accent: str) -> list[Glyph]:
    """한 줄을 글자 단위로 편다. 강조 구절은 굵은 글꼴과 강조색."""
    out: list[Glyph] = []
    for k, word in enumerate(line):
        out += [(" ", plain, color)] if k else []
        out += [(ch, strong if emph else plain, accent if emph else color) for text, emph in word for ch in text]
    return out


def draw_line(d: ImageDraw.ImageDraw, glyphs: Sequence[Glyph], x: float, baseline: float, tracking: float) -> None:
    for g in glyphs:
        d.text((x, baseline), g[0], font=g[1], fill=hex_to_rgb(g[2]), anchor="ls")
        x += _advance(g, tracking)


def _block(d: ImageDraw.ImageDraw, text: str, spec: Mapping, family: str, plain_weight: int, color: str, accent: str,
           span: tuple[int, int], top: float, align: str, tracking_em: float) -> float:
    size = int(spec["size_px"])
    strong, plain = load_font(family, int(spec["weight"]), size), load_font(family, plain_weight, size)
    step, tracking = int(size * float(spec["line_height"])), size * tracking_em
    for line in wrap_tokens(tokenize(text), strong, span[1] - span[0]):
        glyphs = line_glyphs(line, plain, strong, color, accent)
        width = sum(_advance(g, tracking) for g in glyphs) - tracking
        x = span[0] if align == "left" else (span[0] + span[1] - width) / 2
        draw_line(d, glyphs, x, top + step / 2 + size * 0.36, tracking)
        top += step
    return top


def _plain_mark(img: Image.Image, look: Mapping, font, mx: int, align: str, size: int) -> Image.Image:
    """로고가 없는 서비스: 주소만 쓴다."""
    w, h = img.size
    y, out = round(h * look["mark_pct"] / 100), img.copy()
    d = ImageDraw.Draw(out)
    d.text((mx if align == "left" else w / 2, y + size / 2), look["name"], font=font, fill=hex_to_rgb(look["mark_color"]),
           anchor="lm" if align == "left" else "mm")
    if look.get("rule"):
        d.line((0, y + size + 20, w, y + size + 20), fill=hex_to_rgb(look["rule"]), width=2)
    return out


def _mark(img: Image.Image, look: Mapping, ctx: Ctx, mx: int, align: str) -> Image.Image:
    """맨 위의 작은 앱 아이콘과 이름. rule 이면 아래에 네 장을 가로지르는 가는 줄을 둔다."""
    w, h = img.size
    size, gap = 46, 14
    font = load_font(look["mark_font"], 600, 29)
    if not look.get("logo"):
        return _plain_mark(img, look, font, mx, align, size)
    source = Image.open(ctx.assets_dir / look["logo"]).convert("RGBA")
    edge = round(source.width * 0.08)      # 아이콘 파일 가장자리의 빈 띠를 걷는다
    logo = source.crop((edge, edge, source.width - edge, source.height - edge)).resize((size, size), Image.LANCZOS)
    plate = Image.new("RGBA", (size, size), "white")
    plate.alpha_composite(logo)
    width = size + gap + font.getlength(look["name"])
    x, y = mx if align == "left" else round((w - width) / 2), round(h * look["mark_pct"] / 100)
    out = img.copy()
    if look.get("mark_ring"):      # 아이콘과 바탕이 같은 브랜드 색이면 묻히므로 흰 테를 두른다
        out.paste(hex_to_rgb("#FFFFFF"), (x - 3, y - 3), smooth_mask((size + 6, size + 6), 15))
    out.paste(plate.convert("RGB"), (x, y), smooth_mask((size, size), 12))
    d = ImageDraw.Draw(out)
    d.text((x + size + gap, y + size / 2), look["name"], font=font, fill=hex_to_rgb(look["mark_color"]), anchor="lm")
    if look.get("rule"):
        d.line((0, y + size + 20, w, y + size + 20), fill=hex_to_rgb(look["rule"]), width=2)
    return out


def render(canvas: Image.Image, layer: Mapping, ctx: Ctx) -> Image.Image:
    look, align = layer["look"], layer.get("align", "left")
    w, h = canvas.size
    mx = int(w * float(layer["margin_x_pct"]) / 100)
    out = _mark(canvas, look, ctx, mx, align)
    d, top = ImageDraw.Draw(out), float(int(h * float(layer["margin_top_pct"]) / 100))
    typo, fam = ctx.typography, ctx.typography["families"]
    if ctx.slide.get("headline"):
        top = _block(d, ctx.slide["headline"], typo["headline"], fam["headline"], look["plain_weight"], layer["text_color"],
                     layer["emphasis_color"], (mx, w - mx), top, align, look["tracking"]) + int(layer["gap_px"])
    if ctx.slide.get("body"):
        _block(d, ctx.slide["body"], typo["body"], fam["body"], int(typo["body"]["weight"]), layer["body_color"],
               layer["body_color"], (mx, w - mx), top, align, -0.01)
    return out
