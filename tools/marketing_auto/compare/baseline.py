"""전(before): 기존 프로필·기존 카피를 자동 수정 없이, 모델 없이 그대로 렌더하고 잰다.

조합·파일 이름 규칙은 after 와 같다(`ComboKey.id`). tools/marketing 에는 아무것도 쓰지 않는다.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Mapping, Sequence

from marketing_auto.autofix.loop import ComboKey, build_preset, measure_all
from marketing_auto.bridge import load_app, motion_for, render_to_files, render_video, shots_of
from marketing_auto.inputs import combos_for, existing_voices
from marketing_auto.pipeline import ASSETS_DIR, _fresh_dir, combo_keys, select_combos


def _render(key: ComboKey, preset: Mapping, shots: Sequence[Path], out: Path) -> list[str]:
    if key.aspect == "9:16":
        target = out / f"{key.id}.mp4"
        render_video(preset, shots, ASSETS_DIR, target, motion_for(preset))
        return [target.name]
    return [row["file"] for row in render_to_files(preset, shots, out, ASSETS_DIR)]


def before_entry(key: ComboKey, rows: Sequence[Mapping], files: Sequence[str]) -> dict:
    """run.json 의 combos 항목과 같은 모양. 수정이 없으므로 initial == 최종, fixes/escalations 는 빈 값."""
    warnings = [list(r["warnings"]) for r in rows]
    metrics = [r["metrics"] for r in rows]
    return {"id": key.id, "aspect": key.aspect, "files": list(files), "fixes": [], "escalations": [],
            "warnings_initial": warnings, "metrics_initial": metrics, "warnings": warnings, "metrics": metrics}


def render_before(app_id: str, out_dir: Path, *, only: Sequence[tuple[str, str]] | None = None) -> dict:
    """out/<app>/before/ 를 비우고 기존 카피로 렌더한 뒤 run.json 과 같은 모양의 dict 를 돌려준다."""
    t0 = time.monotonic()
    app = load_app(app_id)
    voices = existing_voices(app)
    declared = combos_for(app, voices, only)
    combos = select_combos(declared, declared, only)
    shots = shots_of(app)
    before = _fresh_dir(Path(out_dir) / app_id / "before")
    entries = []
    for key in combo_keys(combos):
        preset = build_preset(key, voices[key.voice], app)
        rows = measure_all(preset, shots)
        entries.append(before_entry(key, rows, _render(key, preset, shots, before)))
    videos = [f for e in entries if e["aspect"] == "9:16" for f in e["files"]]
    doc = json.loads(json.dumps({"app": app_id, "combos": entries, "videos": videos,
                                 "seconds": round(time.monotonic() - t0, 2)}, ensure_ascii=False))
    (before / "run.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return doc
