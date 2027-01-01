"""수동 채널용 폴더 만들기: 문구.txt, 제목.txt, 01.jpg..., 체크리스트.md."""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any, Mapping, Optional

from channels.manual import render_text
from common.hosting import is_url
from hub import store
from hub.contract import Channel, validate_post
from hub.registry import get_channel

OWN_FILES = re.compile(r"\d{2}\.[a-z0-9]{1,5}|문구\.txt|제목\.txt|미디어_주소\.txt|체크리스트\.md")
APPROVED = ("approved", "manual_ready", "published")


def checklist(post: Mapping[str, Any], ch: Channel, media: list, problems: list) -> str:
    """순수 함수."""
    stop = [] if post["status"] in APPROVED else [f"> 아직 승인되지 않은 홍보물입니다 (상태 {post['status']}). 승인 전에는 올리지 마세요.", ""]
    todo = [*ch.setup_steps, "문구에 사실과 다른 내용이 없는지 확인한다.", "다른 채널에 올린 문구와 같지 않은지 확인한다.",
            *(["제목.txt 를 제목 칸에 붙여 넣는다."] if post.get("title") else []), "문구.txt 를 본문에 붙여 넣는다.",
            *([f"미디어 {len(media)}개를 번호 순서대로 올린다."] if media else []),
            *(["AI 생성 콘텐츠 표시를 켠다."] if post.get("ai_generated") else []),
            f"올린 뒤 기록한다: hub resolve {post['id']} published --url <게시물 주소>"]
    return "\n".join([f"# {ch.label} 수동 게시 체크리스트", "", *stop, f"- 앱: {post['app']}", f"- 홍보물 ID: {post['id']}",
                      f"- 예약 시각: {post.get('scheduled_at') or '없음'}", f"- 올리는 곳: {ch.setup_url}", "",
                      *(["## 먼저 고칠 것", "", *(f"- {e}" for e in problems), ""] if problems else []),
                      "## 순서", "", *(f"- [ ] {s}" for s in todo), ""])


def build_package(post: Mapping[str, Any], out: Optional[Path] = None) -> Path:
    """저장소에 있는 홍보물만 받는다. <out>/<post_id>/ 를 만들고 그 경로를 돌려준다. 다시 부르면 우리가 만든 파일만 바꾼다."""
    post = store.get(post["id"])       # 넘겨받은 내용이 아니라 저장된 내용을 쓴다
    ch = get_channel(post["channel"])
    if not ch.manual:
        raise store.StoreError(f"{ch.label} 은 API 로 게시하는 채널이라 패키지를 만들지 않음")
    paths = store.media_paths(post)
    local, urls = [Path(m) for m in paths if not is_url(m)], [m for m in paths if is_url(m)]
    gone = [p.name for p in local if not p.is_file()]
    if gone:
        raise store.StoreError(f"미디어 파일 없음: {', '.join(gone)}")
    folder = (out or store.state_dir() / "packages") / post["id"]
    folder.mkdir(parents=True, exist_ok=True)
    for old in (f for f in folder.iterdir() if f.is_file() and OWN_FILES.fullmatch(f.name)):
        old.unlink()
    for i, src in enumerate(local, 1):
        shutil.copyfile(src, folder / f"{i:02d}{src.suffix.lower()}")
    texts = {"문구.txt": render_text(post), "제목.txt": post.get("title") or "", "미디어_주소.txt": "\n".join(urls),
             "체크리스트.md": checklist(post, ch, paths, validate_post(ch, {**post, "media": paths}))}
    for name, body in texts.items():
        if body or name in ("문구.txt", "제목.txt"):
            (folder / name).write_text(body.rstrip("\n") + "\n" if body else "", encoding="utf-8")
    return folder
