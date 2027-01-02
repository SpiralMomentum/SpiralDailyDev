"""기존 템플릿이 만든 프리셋에 고급형 모양을 입힌다 (순수 함수) + 렌더러 연결.

look 이 없는 프리셋은 그대로 돌려주고 기존 그리기 함수도 그대로 부르므로, 기존 스타일의 결과는 바뀌지 않는다.
"""
from __future__ import annotations

from typing import Callable, Mapping, MutableMapping

from PIL import Image

from marketing_auto.premium import caption as caption_look, device, tones
from marketing_auto.premium.backdrop import BACKDROPS
from marketing_auto.premium.styles import SANS
from template.layers import Ctx

MARGIN_X_PCT = 7
BODY = {"size_px": 35, "weight": 500, "line_height": 1.45}
TONES = {"light": tones.light_tones, "paper": tones.paper_tones, "solid": tones.solid_tones, "night": tones.night_tones}


def _background(look: Mapping, t: Mapping) -> dict:
    """ground = 캡션 뒤에 깔리는 색 중 가장 짙은 것. 대비 검사가 이 색으로 잰다."""
    return {"type": "background", "kind": look["backdrop"], "look": {"tones": t}, "per_slide_color": True,
            "palette_per_slide": [t[look["ground"]]]}


def _caption(layer: Mapping, look: Mapping, t: Mapping, app: Mapping) -> dict:
    c = look["caption"]
    return {**layer, "margin_x_pct": MARGIN_X_PCT, "margin_top_pct": c["top"], "gap_px": c["gap"], "text_color": t["ink"],
            "body_color": t["sub"], "emphasis_color": t["accent"],
            "look": {"plain_weight": c["plain_weight"], "tracking": c["tracking"], "rule": t[c["rule"]] if "rule" in c else None,
                     "mark_ring": look["tones"] == "solid", "mark_pct": 4.4, "mark_font": SANS, "mark_color": t["sub"], "name": app.get("address") or app["name"], "logo": app["brand"].get("logo")}}


def dress(preset: Mapping, app: Mapping, style: Mapping) -> dict:
    """look 이 있는 스타일이면 배경, 캡션, 화면 레이어와 글자 모양을 바꾼 새 프리셋."""
    look = style.get("look")
    if not look:
        return dict(preset)
    t, c = TONES[look["tones"]](app["brand"]["primary"]), look["caption"]
    change: Mapping[str, Callable[[Mapping], dict]] = {
        "background": lambda _: _background(look, t), "caption": lambda l: _caption(l, look, t, app),
        "screen": lambda l: {**l, "trim_sides": False, "look": {**look["screen"], "tones": t, "address": app.get("address") or app["name"]}}}
    typo = {"families": {"headline": style["font"], "body": SANS}, "body": BODY,
            "headline": {"size_px": style["h_px"], "weight": c["weight"], "line_height": c["line"]}}
    return {**preset, "typography": typo, "layers": [change.get(l["type"], dict)(l) for l in preset["layers"]],
            "tall": {"margin_top_pct": c["tall_top"], "mark_pct": 7.4}}


def tall(preset: Mapping) -> dict:
    """9:16 로 바꾼 프리셋의 캡션 자리를 다시 맞춘다."""
    spec = preset.get("tall")
    if not spec:
        return dict(preset)

    def caption(layer: Mapping) -> dict:
        return {**layer, "margin_top_pct": spec["margin_top_pct"], "look": {**layer["look"], "mark_pct": spec["mark_pct"]}}

    return {**preset, "layers": [caption(l) if l["type"] == "caption" else l for l in preset["layers"]]}


# ---------- 렌더러 연결 ----------

Renderer = Callable[[Image.Image, Mapping, Ctx], Image.Image]


def _backdrop(canvas: Image.Image, layer: Mapping, ctx: Ctx) -> Image.Image:
    return BACKDROPS[layer["kind"]](canvas.size, ctx.index, ctx.count, layer["look"]["tones"])


def _either(premium: Renderer, original: Renderer) -> Renderer:
    def draw(canvas: Image.Image, layer: Mapping, ctx: Ctx) -> Image.Image:
        return (premium if "look" in layer else original)(canvas, _with_override(layer, ctx) if "look" in layer else layer, ctx)
    draw.premium = True
    return draw


def _with_override(layer: Mapping, ctx: Ctx) -> dict:
    return {**layer, **((ctx.slide.get("layers") or {}).get(layer["type"]) or {})}


def register(renderers: MutableMapping[str, Renderer]) -> None:
    """부수효과: 렌더러 표의 세 항목을 'look 이 있으면 고급형, 없으면 원래 함수' 로 감싼다. 두 번 불러도 한 번만 감싼다."""
    for kind, premium in (("background", _backdrop), ("caption", caption_look.render), ("screen", device.render)):
        if not getattr(renderers[kind], "premium", False):
            renderers[kind] = _either(premium, renderers[kind])
