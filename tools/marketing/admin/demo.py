"""데모: 임시 상태 폴더에 예시 홍보물을 만들고 외부 호출을 전부 막는다.

__main__ 이 MKT_STATE_DIR, MKT_ENV_FILE 을 임시 경로로 바꾼 뒤에만 import 한다.
막는 방법은 세 겹이다: (1) 채널의 외부 호출 함수를 모두 가짜로 교체, (2) 공통 HTTP 전송 함수 교체,
(3) 프로세스 감사 훅으로 루프백이 아닌 모든 소켓 연결과 DNS 조회, 하위 프로세스 실행을 거부.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Optional

from admin import api
from common import http_api
from common.envfile import ENV_FILE, MARKETING_DIR
from hub import registry, rest, store
from hub.contract import Channel, EnvKey, Published, TokenInfo
from hub.env import save_env

ASSETS = MARKETING_DIR / "instagram/jobs/assets"
SHOTS = MARKETING_DIR / "assets/shots"
FONT = "/System/Library/Fonts/AppleSDGothicNeo.ttc"
ANY = {"text": (0, 0), "image": (1, 1), "carousel": (2, 10), "video": (1, 1), "article": (0, 20)}
AUTO = {"bluesky": ("Bluesky", 300), "devto": ("DEV", 100000), "discord": ("Discord", 2000), "facebook": ("Facebook", 63206),
        "instagram": ("Instagram", 2200), "linkedin": ("LinkedIn", 3000), "mastodon": ("Mastodon", 500),
        "pinterest": ("Pinterest", 500), "telegram": ("Telegram", 4096), "threads": ("Threads", 500), "x": ("X", 280),
        "youtube": ("YouTube", 5000)}
MANUAL = {"tiktok": "TikTok", "reddit": "Reddit", "producthunt": "Product Hunt", "naver_blog": "네이버 블로그", "tistory": "티스토리",
          "brunch": "브런치", "clien": "클리앙", "dcinside": "디시인사이드", "medium": "Medium", "kakao": "카카오톡 채널"}
NOT_READY = frozenset({"x", "linkedin", "pinterest"})
REFRESHED = "demo-refreshed-token"
REFRESH_KEY = {"instagram": "MKT_IG_TOKEN", "threads": "MKT_THREADS_TOKEN"}
TOKEN_DAYS = {"instagram": 5, "threads": 41, "facebook": None}


# ---------------------------------------------------------------- 외부 호출 차단

class DemoBlocked(OSError):
    pass


_lock_subprocess = {"on": False}


def _local_ffmpeg(event: str, args: tuple) -> bool:
    """영상 규격 검증이 로컬 파일을 읽는 호출만 허용한다 (순수 함수)."""
    argv = [str(a) for a in ([args[0], *args[1]] if isinstance(args[1], (list, tuple)) else args[:2])] if len(args) > 1 else [str(args[0])]
    return event != "os.system" and Path(argv[0]).name.startswith(("ffmpeg", "ffprobe")) and not any("://" in a for a in argv)


def _audit(event: str, args: tuple) -> None:
    if event in ("socket.connect", "socket.sendto"):
        addr = args[1]
        if not (isinstance(addr, tuple) and str(addr[0]) in ("127.0.0.1", "::1")):
            raise DemoBlocked("데모에서는 외부 연결을 하지 않음")
    elif event in ("socket.getaddrinfo", "socket.gethostbyname"):
        if args[0] not in ("127.0.0.1", "localhost", "::1", None):
            raise DemoBlocked("데모에서는 외부 연결을 하지 않음")
    elif event in ("subprocess.Popen", "os.system", "os.posix_spawn", "os.exec") and _lock_subprocess["on"] and not _local_ffmpeg(event, args):
        raise DemoBlocked("데모에서는 외부 프로그램을 실행하지 않음")


def _blocked(*a: Any, **k: Any) -> Any:
    raise DemoBlocked("데모에서는 외부 연결을 하지 않음")


def block_network() -> None:
    sys.addaudithook(_audit)
    rest.transport = _blocked
    http_api.send = _blocked


def lock_subprocess() -> None:
    """예시 영상 생성과 브라우저 열기가 끝난 뒤 호출한다."""
    _lock_subprocess["on"] = True


# ---------------------------------------------------------------- 가짜 채널

def _publish(env: Mapping[str, str], post: Mapping[str, Any]) -> Published:
    time.sleep(4)
    return Published(f"demo-{post['id'][-6:]}", f"https://example.com/demo/{post['id']}")


def _token_info(cid: str, env: Mapping[str, str]) -> TokenInfo:
    days = 60 if REFRESHED in env.values() else TOKEN_DAYS.get(cid)
    at = (datetime.now(timezone.utc) + timedelta(days=days, hours=1)).isoformat(timespec="seconds") if days is not None else None
    return TokenInfo(at, "데모 값" if at else "만료 없음 (데모 값)", refreshable=cid in ("instagram", "threads"))


def _stub(cid: str) -> Channel:
    manual = cid in MANUAL
    label, size = (MANUAL[cid], 100000) if manual else AUTO[cid]
    return Channel(id=cid, label=label, types=ANY, text_max=size, manual=manual,
                   env=() if manual else (EnvKey(f"MKT_{cid.upper()}_TOKEN", f"{label} 개발자 콘솔에서 발급"),),
                   setup_url="" if manual else "https://example.com/console",
                   setup_steps=("해당 사이트에 로그인해 글쓰기 화면을 연다", "패키지의 본문과 이미지를 붙여 넣고 게시한다") if manual
                   else ("계정을 만든다", "개발자 콘솔에서 앱을 등록한다", "토큰을 발급해 .env 에 넣는다"))


def demo_channel(ch: Channel) -> Channel:
    """외부로 나가는 함수를 모두 바꾼다. 검증과 설정 도움말은 실제 것을 쓴다."""
    def no_network_check(env: Mapping[str, str]) -> dict:
        return {"account": "demo_account", "note": "데모 응답 (실제 조회 아님)"}
    auto = not ch.manual
    return replace(ch, publish=_publish if auto else None, check=no_network_check if auto else None,
                   token_info=(lambda env: _token_info(ch.id, {k.name: env.get(k.name, "") for k in ch.env})) if auto else None,
                   refresh=(lambda env: {REFRESH_KEY[ch.id]: REFRESHED}) if ch.id in REFRESH_KEY else None, delete=None, metrics=None)


def demo_channels() -> Mapping[str, Channel]:
    real, err = api.channels()
    if err:
        print(f"[demo] {err} (예시 채널로 대신함)", file=sys.stderr)
    ids = [*AUTO, *MANUAL, *(c for c in real if c not in AUTO and c not in MANUAL)]
    return MappingProxyType({i: demo_channel(real.get(i) or _stub(i)) for i in ids})


def demo_env(chs: Mapping[str, Channel]) -> dict:
    return {k.name: f"demo-{k.name.lower()}" for c in chs.values() if c.id not in NOT_READY for k in c.env if k.required}


# ---------------------------------------------------------------- 예시 소재

def _font(size: int, index: int = 6) -> Any:
    from PIL import ImageFont
    try:
        return ImageFont.truetype(FONT, size, index=index)
    except OSError:
        return ImageFont.load_default(size)


def poster(dst: Path, size: tuple, app: str, shot: str, headline: str, bg: str, fg: str) -> str:
    """단색 배경 + 문구 + 실제 앱 화면. 가로형은 화면을 오른쪽에, 나머지는 아래에 둔다."""
    from PIL import Image, ImageDraw
    w, h = size
    wide = w > h * 1.2
    im = Image.new("RGB", size, bg)
    with Image.open(SHOTS / app / "ko" / shot) as s:
        sw = int(w * (0.27 if wide else 0.62))
        phone = s.convert("RGB").resize((sw, int(s.height * sw / s.width)))
    mask = Image.new("L", phone.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, *phone.size), radius=sw // 12, fill=255)
    fs = int(min(w, h) * (0.1 if wide else 0.085))
    pad = int(min(w, h) * 0.09)
    im.paste(phone, (w - sw - pad * 2, pad) if wide else ((w - sw) // 2, pad * 2 + int(fs * 1.3) * (headline.count("\n") + 1)), mask)
    ImageDraw.Draw(im).multiline_text((pad, pad), headline, font=_font(fs), fill=fg, spacing=fs // 4)
    im.save(dst, quality=88)
    return str(dst)


def clip(dst: Path, stills: list) -> Optional[str]:
    """정지 이미지 두 장을 잇는 5초 영상. ffmpeg 이 없으면 None."""
    try:
        import imageio_ffmpeg
        inputs = [a for s in stills for a in ("-loop", "1", "-t", "3", "-i", s)]
        scale = "scale=1080:1920,setsar=1,fps=30,format=yuv420p"
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", *inputs,
                        "-f", "lavfi", "-t", "5.5", "-i", "anullsrc=r=44100:cl=stereo", "-filter_complex",
                        f"[0]{scale}[a];[1]{scale}[b];[a][b]xfade=transition=slideleft:duration=0.5:offset=2.5[v]", "-map", "[v]", "-map", "2:a", "-c:a", "aac", "-preset", "veryfast",
                        "-c:v", "libx264", "-movflags", "+faststart", str(dst)], check=True, timeout=60)
        return str(dst)
    except (ImportError, RuntimeError, OSError, subprocess.SubprocessError) as e:
        print(f"[demo] 예시 영상 생략: {type(e).__name__}", file=sys.stderr)
        return None


def make_media(d: Path) -> dict:
    d.mkdir(parents=True, exist_ok=True)
    memo, beast, luck = ("daily_memo", "#FFC107", "#1F1A08"), ("world_of_beast", "#0B3F6A", "#F3F7FA"), ("luck_insight", "#FF8C32", "#2A1300")

    def p(name: str, size: tuple, app: tuple, shot: str, text: str) -> str:
        return poster(d / f"{name}.jpg", size, app[0], shot, text, app[1], app[2])
    v1 = p("v1", (1080, 1920), memo, "1_add.png", "열면 바로\n적을 수 있어요")
    v2 = p("v2", (1080, 1920), memo, "3_calendar.png", "날짜별로\n다시 보기")
    b1 = p("b1", (1080, 1920), beast, "0_list.png", "가루다라는 새를\n처음 알았어요")
    b2 = p("b2", (1080, 1920), beast, "3_map.png", "지도로도\n볼 수 있어요")
    return {
        "feed": [str(ASSETS / f"daily_memo_feed_4x5_{i}.jpg") for i in range(3)],
        "memo_wide": p("memo_wide", (1600, 900), memo, "0_list.png", "복잡함을 덜어낸\n메모"),
        "beast_wide": p("beast_wide", (1600, 900), beast, "0_list.png", "이름 아래\n한 줄 설명"),
        "beast_map": p("beast_map", (1600, 900), beast, "3_map.png", "목록과 지도,\n두 가지"),
        "beast_sq": p("beast_sq", (1200, 1200), beast, "1_details.png", "카드 한 장에\n한 마리"),
        "beast_pin": p("beast_pin", (1000, 1500), beast, "2_details_favorite.png", "마음에 들면\n별만 누르면 돼요"),
        "luck_45": p("luck_45", (1080, 1350), luck, "0_pick.png", "물음표 네 개 중\n하나만 골라요"),
        "luck_45b": p("luck_45b", (1080, 1350), luck, "1_result.png", "결과는\n열 때마다 달라요"),
        "luck_wide": p("luck_wide", (1600, 800), luck, "0_pick.png", "오늘은 몇 번?"),
        "memo_video": clip(d / "memo.mp4", [v1, v2]), "beast_video": clip(d / "beast.mp4", [b1, b2]),
    }


# ---------------------------------------------------------------- 예시 홍보물

PATHS: Mapping[str, tuple] = {
    "draft": (), "pending": ("pending",), "rejected": ("pending", "rejected"), "approved": ("pending", "approved"),
    "publishing": ("pending", "approved", "publishing"), "published": ("pending", "approved", "publishing", "published"),
    "failed": ("pending", "approved", "publishing", "failed"), "needs_check": ("pending", "approved", "publishing", "needs_check"),
    "manual_ready": ("pending", "approved", "manual_ready")}


def series(now: datetime, age_h: float, top: Mapping[str, int], n: int = 9) -> dict:
    """처음에 빠르게 늘고 점점 느려지는 예시 추이."""
    pts = [{"at": (now - timedelta(hours=age_h * (1 - i / n))).isoformat(timespec="seconds"),
            **{k: round(v * (1 - (1 - i / n) ** 2.2)) for k, v in top.items()}} for i in range(1, n + 1)]
    return {"latest": pts[-1], "series": pts}


def put(now: datetime, status: str, age_h: float, *, metrics: Mapping[str, int] | None = None, error: str = "",
        due_h: float | None = None, **spec: Any) -> dict:
    post = store.create(source="demo", scheduled_at=(now + timedelta(hours=due_h)).isoformat() if due_h is not None else None, **spec)
    for s in PATHS[status]:
        at = (now - timedelta(hours=age_h / 2)).isoformat(timespec="seconds")
        extra = {"approved": {"approval": {"by": "demo", "at": at, "content_key": store.content_key(post)}},
                 "published": {"result": {"media_id": "demo", "permalink": f"https://example.com/demo/{post['id']}", "published_at": at}},
                 }.get(s, {}) | ({"error": {"at": at, "message": error, "code": None, "transient": False}} if error and s == status else {})
        post = store.transition(post["id"], s, "데모", **extra)
    made = (now - timedelta(hours=age_h)).isoformat(timespec="seconds")
    late = now.isoformat(timespec="seconds") if status == "publishing" else (now - timedelta(hours=age_h / 2)).isoformat(timespec="seconds")
    hist = [{**h, "at": made if i == 0 else late} for i, h in enumerate(post["history"])]
    with store.locked():
        return store._write({**post, "created_at": made, "updated_at": late if PATHS[status] else made, "history": hist,
                             "metrics": series(now, age_h / 2, metrics) if metrics else None})


ARTICLE = """메모 앱을 만들면서 가장 먼저 정한 것은 **넣지 않을 것**이었다.

## 첫 화면은 목록

앱을 열면 목록이 나온다. 버튼 하나로 바로 적는다.

- 제목은 비워도 된다
- 저장하면 목록 맨 아래에 붙는다
- 달력에서 날짜별로 다시 본다

```dart
final memos = await repository.findAll();
```

코드는 [예시 링크](https://example.com/source)에 있다."""
BLOG = """메모가 필요한 순간은 대개 짧습니다. 그래서 여는 시간부터 줄였습니다.

앱을 열면 목록이 바로 보이고, 버튼 하나로 새 메모를 적습니다.

적어 둔 메모는 달력에서 날짜별로 다시 볼 수 있습니다."""


def seed(m: Mapping[str, Any], now: datetime) -> None:
    memo = {"app": "daily_memo", "link": "https://example.com/daily-memo", "campaign": "launch"}
    beast = {"app": "world_of_beast", "link": "https://example.com/world-of-beast", "campaign": "monster_card"}
    luck = {"app": "luck_insight", "link": "https://example.com/luck-insight", "campaign": "daily_pick"}
    rows = [
        ("pending", 2, dict(memo, channel="instagram", type="carousel", media=m["feed"], due_h=20,
                            text="미, 메모\n복잡함을 덜어낸 메모 앱. 열면 바로 쓸 수 있어요.\n\n목록, 추가, 달력. 화면은 세 가지가 전부예요.", tags=["메모앱", "미메모", "생산성"])),
        ("pending", 3, dict(beast, channel="x", type="image", media=[m["beast_wide"]], text="가루다라는 새를 처음 알았어요.\n카드 한 장에 한 마리씩, 이름과 설명이 적혀 있어요.", tags=["몬스터"], due_h=44)),
        ("pending", 4, dict(memo, channel="youtube", type="video", media=[m["memo_video"]], title="열면 바로 적는 메모 앱, 미 메모", text="버튼 하나로 새 메모를 적고, 달력에서 날짜별로 다시 봅니다.", tags=["메모앱", "Shorts"], due_h=68)),
        ("failed", 6, dict(luck, channel="facebook", type="carousel", media=[m["luck_45"], m["luck_45b"]], text="물음표 네 개 중 하나만 골라요. 결과는 열 때마다 달라요.", tags=["럭인사이트"],
                           error="Facebook 게시: HTTP 400 이미지 형식을 처리할 수 없음 (예시 오류)")),
        ("needs_check", 5, dict(memo, channel="threads", type="carousel", media=m["feed"], text="메모 앱에서 빼 본 것들.\n폴더, 계정, 첫 화면 안내.\n\n여러분은 무엇부터 뺄 것 같나요?", tags=["메모앱"],
                                error="Threads 게시: 네트워크 오류 (TimeoutError). 게시 여부를 알 수 없음 (예시 오류)")),
        ("publishing", 1, dict(beast, channel="telegram", type="image", media=[m["beast_map"]], text="목록과 지도, 두 가지로 볼 수 있어요.\n나라는 코드로 표시돼요.")),
        ("manual_ready", 7, dict(memo, channel="tiktok", type="video", media=[m["memo_video"]], text="열면 바로 적는 메모", tags=["메모", "생산성"])),
        ("manual_ready", 8, dict(memo, channel="naver_blog", type="article", media=m["feed"][:2], title="메모 앱에서 가장 먼저 뺀 것", text=BLOG, tags=["메모앱", "앱추천"])),
        ("approved", 9, dict(beast, channel="bluesky", type="carousel", media=[m["beast_wide"], m["beast_map"]], text="이름 아래 한 줄 설명이 있어요. 읽다 보면 다음 카드가 궁금해져요.", tags=["몬스터"], due_h=5)),
        ("approved", 10, dict(luck, channel="kakao", type="image", media=[m["luck_wide"]], title="오늘은 몇 번?", text="물음표 네 개 중 하나를 골라 보세요.", due_h=21)),
        ("approved", 11, dict(luck, channel="reddit", type="text", title="I made a tiny app where you pick one of four question marks", text="No accounts, no feed. You pick one, and the result is random every time.\n\nWould love to hear what you would add.", options={"subreddit": "SideProject"})),
        ("draft", 12, dict(beast, channel="pinterest", type="image", media=[m["beast_pin"]], title="마음에 들면 별만 누르면 돼요", text="이름과 설명이 적힌 몬스터 카드. 즐겨찾기는 별 하나예요.", tags=["몬스터", "일러스트"])),
        ("draft", 13, dict(memo, channel="linkedin", type="image", media=[m["memo_wide"]], text="기능을 더하는 대신 빼는 쪽으로 메모 앱을 만들었습니다.\n\n남긴 화면은 목록, 추가, 달력 세 개입니다. 무엇을 남길지보다 무엇을 포기할지가 더 오래 걸렸습니다.", tags=["제품개발"])),
        ("draft", 14, dict(memo, channel="brunch", type="article", media=[m["memo_wide"]], title="넣지 않을 것부터 정하기", text=BLOG, due_h=-3)),
        ("published", 30, dict(memo, channel="devto", type="article", title="Building a memo app by removing things", text=ARTICLE, tags=["flutter", "dart", "mobile", "ux"], metrics={"views": 412, "likes": 23, "comments": 4})),
        ("published", 52, dict(beast, channel="mastodon", type="image", media=[m["beast_sq"]], text="카드 한 장에 한 마리.\n오늘의 카드는 이름과 설명만 있어요.", tags=["몬스터", "인디앱"], metrics={"likes": 12, "shares": 5, "comments": 2})),
        ("published", 76, dict(beast, channel="instagram", type="video", media=[m["beast_video"]], text="지도로도 볼 수 있어요.", tags=["몬스터", "야수의세계"], metrics={"views": 1840, "likes": 96, "comments": 7, "shares": 11})),
        ("published", 100, dict(memo, channel="discord", type="image", media=[m["memo_wide"]], text="**미, 메모** 새 소식\n달력에서 날짜별로 메모를 다시 볼 수 있어요.")),
        ("published", 120, dict(luck, channel="threads", type="text", text="오늘은 몇 번을 골랐나요?\n저는 항상 세 번째요.", metrics={"views": 263, "likes": 9, "comments": 6})),
        ("published", 140, dict(memo, channel="clien", type="article", media=[m["feed"][0]], title="[직접 홍보] 메모 앱을 만들었습니다", text=BLOG)),
        ("rejected", 50, dict(luck, channel="x", type="text", text="무조건 맞히는 운세 앱!")),
        ("draft", 15, dict(memo, channel="producthunt", type="carousel", media=[m["memo_wide"], m["beast_wide"]], title="Mi, Memo", text="A memo app with three screens: list, add, calendar.", tags=["Productivity", "Android"])),
        ("draft", 16, dict(beast, channel="medium", type="article", media=[m["beast_wide"]], title="One creature per card", text=ARTICLE, tags=["Design"])),
        ("draft", 17, dict(memo, channel="tistory", type="article", media=[m["memo_wide"]], title="달력에서 메모 다시 보기", text=BLOG, tags=["메모앱"])),
        ("draft", 18, dict(beast, channel="dcinside", type="image", media=[m["beast_wide"]], title="몬스터 카드 앱 만들어 봄", text="카드 한 장에 한 마리.\n별 누르면 즐겨찾기 됨.")),
    ]
    for status, age, spec in rows:
        if None not in spec.get("media", []):
            put(now, status, age, **spec)


def start(tmp: Path) -> api.Ctx:
    """임시 폴더 준비 -> 차단 -> 가짜 채널 등록 -> 예시 생성."""
    if Path(os.environ.get("MKT_STATE_DIR", "/")).parent != tmp or ENV_FILE.parent != tmp:
        raise RuntimeError("데모는 임시 상태 폴더와 임시 설정 파일에서만 실행한다")
    block_network()
    chs = demo_channels()
    registry.all_channels = lambda: chs  # engine 과 api 가 모두 이 함수를 거친다
    save_env(demo_env(chs), ENV_FILE)   # 임시 파일이라 토큰 저장과 지우기도 그대로 해 볼 수 있다
    seed(make_media(tmp / "make"), datetime.now(timezone.utc))
    return api.Ctx(demo=True, by="demo")

