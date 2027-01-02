"""웹 페이지를 휴대폰과 PC 크기로 찍는다 (부수효과: 브라우저 실행, 파일 쓰기).

capture.yaml
  url: https://example.com
  shots:
    - {name: home, path: /}
    - {name: play, path: /play, steps: [{click: "button.start"}, {wait: 500}, {js: "..."}]}
seed 를 적으면 난수를 고정해 휴대폰과 PC 에 같은 내용이 나오고, 다시 찍어도 같다 (shots 항목마다 따로 줄 수 있다).
focus 에 선택자를 적으면 그 요소의 위치를 사진 옆 <이름>.json 에 남긴다. 휴대폰 화면을 자를 때 그 부분이 보이게 고른다.
steps 는 적힌 순서대로 실행한다. 사이트에 글을 쓰거나 결제하는 동작은 넣지 않는다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Sequence
from urllib.parse import urljoin, urlsplit

import yaml

from marketing_auto.web.sites import PC_PREFIX, site_dir

SETTLE_MS, TIMEOUT_MS, MAX_LINKS = 500, 20_000, 3
STEPS = ("click", "wait", "js")
MAX_TITLE = 30
_NAME = re.compile(r"[a-z0-9][a-z0-9_]*")      # 파일 이름이 되므로 폴더를 벗어날 수 없는 글자만
DEFAULT_COLOR = "#4F46E5"
# 페이지가 쓰는 난수(Math.random, crypto.getRandomValues)를 seed 로 정해지는 수열로 바꾼다
FIX_RANDOM = """(() => { let s = %d >>> 0;
const next = () => { s = (s + 0x6D2B79F5) >>> 0; let t = Math.imul(s ^ (s >>> 15), 1 | s);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
Math.random = next;
crypto.getRandomValues = (a) => { const size = 2 ** (8 * a.BYTES_PER_ELEMENT); for (let i = 0; i < a.length; i++) a[i] = Math.floor(next() * size); return a; };
})()"""


@dataclass(frozen=True)
class Device:
    prefix: str
    width: int
    height: int
    scale: int
    mobile: bool


DEVICES = (Device("", 390, 844, 3, True), Device(PC_PREFIX, 1000, 680, 2, False))


def check_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError(f"http(s) 주소가 아니다: {url!r}")
    return url


def page_url(base: str, path: str) -> str:
    """찍을 주소. 다른 사이트나 file:// 처럼 내 컴퓨터를 가리키면 ValueError."""
    url = check_url(urljoin(base, str(path)))
    if urlsplit(url)[:2] != urlsplit(base)[:2]:
        raise ValueError(f"capture.yaml: path 는 {base} 안의 경로여야 한다: {path!r}")
    return url


def check_capture(spec: Mapping) -> dict:
    """촬영 설정 검사. 문제가 있으면 ValueError."""
    check_url(str(spec.get("url", "")))
    shots = spec.get("shots") or []
    names = [s.get("name") for s in shots]
    if not shots or not all(names) or len(set(names)) != len(names):
        raise ValueError("capture.yaml: shots 가 비었거나 name 이 없거나 겹친다")
    unsafe = [n for n in names if not _NAME.fullmatch(str(n))]
    if unsafe:
        raise ValueError(f"capture.yaml: name 은 영문 소문자, 숫자, _ 만 쓴다: {unsafe}")
    for s in shots:
        page_url(spec["url"], s.get("path", "/"))
    bad = [step for s in shots for step in s.get("steps") or [] if len(step) != 1 or next(iter(step)) not in STEPS]
    if bad:
        raise ValueError(f"capture.yaml: 모르는 동작 {bad} (쓸 수 있는 것: {', '.join(STEPS)})")
    return dict(spec)


def file_name(index: int, name: str, device: Device) -> str:
    return f"{device.prefix}{index}_{name}.png"


def pick_links(base: str, hrefs: Sequence[str]) -> list[str]:
    """같은 사이트 안의 서로 다른 경로를 나온 순서대로 몇 개만."""
    here = urlsplit(base)
    found = [urlsplit(urljoin(base, h)) for h in hrefs]
    paths = [p.path or "/" for p in found if p.scheme in ("http", "https") and p.netloc == here.netloc]
    return [p for p in dict.fromkeys(paths) if p != (here.path or "/")][:MAX_LINKS]


def skeleton(site_id: str, url: str, title: str, color: str | None, links: Sequence[str]) -> tuple[dict, dict]:
    """처음 찍는 사이트의 (프로필, 촬영 설정) 초안."""
    parts = urlsplit(url)
    paths = [parts.path or "/", *links]
    names = ["home", *(f"page{i}" for i in range(1, len(paths)))]
    color = color if color and len(color) == 7 and color.startswith("#") else DEFAULT_COLOR
    profile = {"id": site_id, "name": " ".join(title.split())[:MAX_TITLE] or parts.netloc, "address": parts.netloc, "language": "ko", "register": "honorific",
               "font": "system_sd_gothic", "brand": {"primary": color, "accent": color},
               "screens": {n: {"shot": i} for i, n in enumerate(names)}}
    capture = {"url": f"{parts.scheme}://{parts.netloc}", "shots": [{"name": n, "path": p} for n, p in zip(names, paths)]}
    return profile, capture


# ---------- 부수효과 ----------

def _write(path: Path, doc: Mapping) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(dict(doc), allow_unicode=True, sort_keys=False), encoding="utf-8")


def _launch(playwright):
    """설치된 Chrome 을 먼저 쓰고, 없으면 playwright 가 받은 Chromium."""
    try:
        return playwright.chromium.launch(channel="chrome")
    except Exception:  # noqa: BLE001  (Chrome 이 없을 때의 예외 종류가 판마다 다르다)
        return playwright.chromium.launch()


def _page(browser, device: Device, seed: int | None = None):
    context = browser.new_context(viewport={"width": device.width, "height": device.height}, locale="ko-KR",
                                  device_scale_factor=device.scale, is_mobile=device.mobile, has_touch=device.mobile)
    context.set_default_timeout(TIMEOUT_MS)
    if seed is not None:
        context.add_init_script(FIX_RANDOM % int(seed))
    return context.new_page()


def _open(page, url: str) -> None:
    response = page.goto(url, wait_until="load")
    if response is not None and not response.ok:
        raise RuntimeError(f"{url}: HTTP {response.status}")
    page.evaluate("document.fonts.ready.then(() => true)")
    page.wait_for_timeout(SETTLE_MS)


def _step(page, step: Mapping) -> None:
    (action, value), = step.items()
    {"click": lambda: page.click(value), "wait": lambda: page.wait_for_timeout(int(value)),
     "js": lambda: page.evaluate(value)}[action]()


def _focus(page, selector: str, device: Device) -> bytes:
    """요소의 위치 (tools/marketing 의 통합 테스트가 남기는 것과 같은 형식)."""
    box = page.locator(selector).first.bounding_box()
    if box is None:
        raise RuntimeError(f"focus 요소가 보이지 않는다: {selector}")
    rect = [box["x"], box["y"], box["x"] + box["width"], box["y"] + box["height"]]
    return json.dumps({"dpr": device.scale, "rect": rect}).encode()


def discover(browser, site_id: str, url: str) -> tuple[dict, dict]:
    page = _page(browser, DEVICES[1])
    _open(page, url)
    color = page.evaluate("document.querySelector('meta[name=theme-color]')?.content ?? null")
    links = page.evaluate("[...document.querySelectorAll('a[href]')].map(a => a.getAttribute('href'))")
    return skeleton(site_id, page.url, page.title().strip(), color, pick_links(page.url, links))


def shoot(site_id: str, url: str | None, log: Callable[[str], None]) -> dict:
    """사이트를 찍어 shots/ 에 저장한다. url 은 처음 만들 때만 필요하다."""
    folder = site_dir(site_id)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise ValueError("playwright 가 없다: python3 -m pip install -r tools/marketing_auto/requirements-web.txt") from e
    spec_file, created = folder / "capture.yaml", False
    if not spec_file.is_file() and not url:
        raise ValueError(f"{site_id}: 처음 찍는 사이트는 --url 이 필요하다")
    if spec_file.is_file() and url:
        raise ValueError(f"{site_id}: 이미 있는 사이트다. 주소는 {spec_file} 에서 바꾼다")
    with sync_playwright() as p:
        browser = _launch(p)
        try:
            if url:
                profile, capture = discover(browser, site_id, check_url(url))
                _write(folder / "profile.yaml", profile)
                _write(spec_file, capture)
                created = True
            spec = check_capture(yaml.safe_load(spec_file.read_text(encoding="utf-8")))
            files: dict[str, bytes] = {}
            for device in DEVICES:
                for i, shot in enumerate(spec["shots"]):
                    page = _page(browser, device, shot.get("seed", spec.get("seed")))
                    log(f"촬영: {device.prefix}{shot['name']}")
                    _open(page, page_url(spec["url"], shot.get("path", "/")))
                    for step in shot.get("steps") or []:
                        _step(page, step)
                    files[file_name(i, shot["name"], device)] = page.screenshot()
                    if shot.get("focus") and device.mobile:
                        side = Path(file_name(i, shot["name"], device)).with_suffix(".json").name
                        files[side] = _focus(page, shot["focus"], device)
                    page.context.close()
        finally:
            browser.close()
    shots = folder / "shots"      # 모두 찍은 뒤에 한꺼번에 바꿔, 중간에 실패해도 예전 사진이 남는다
    shots.mkdir(parents=True, exist_ok=True)
    for old in [*shots.glob("*.png"), *shots.glob("*.json")]:
        old.unlink()
    for name, data in files.items():
        (shots / name).write_bytes(data)
    return {"ok": True, "site": site_id, "created": created, "shots": sorted(f for f in files if f.endswith(".png")), "folder": str(folder)}
