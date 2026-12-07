"""전후 비교 리포트. build 는 순수 함수, load_after_voices / write_html 이 부수효과(파일 입출력)다."""
from __future__ import annotations

import html
import os
from collections import Counter
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import yaml

from marketing_auto.bridge import kind
from marketing_auto.copygen.lint import lint_slides
from marketing_auto.inputs import Fact, facts_numbers

LIMITS = "사실 여부는 숫자·금지어만 자동 검사함"
MISSING = "없음"
_CONTRAST_KEYS = ("contrast_headline", "contrast_emphasis", "contrast_body")


# --- 순수 ---

def combo_metrics(metrics: Sequence[Mapping]) -> dict:
    """장별 지표 -> 조합 요약. 노출 높이·배율·대비는 최저값, 빈 구간은 최대값(나쁜 쪽)."""
    def pick(key, fn):
        vals = [m[key] for m in metrics if key in m]
        return fn(vals) if vals else None

    contrasts = [m[k] for m in metrics for k in _CONTRAST_KEYS if k in m]
    return {"visible_height_pct": pick("visible_height_pct", min),
            "empty_band_pct": pick("empty_band_pct", max),
            "min_screen_scale": pick("min_screen_scale", min),
            "contrast_min": min(contrasts) if contrasts else None}


def _flat(warnings: Iterable[Iterable[str]]) -> list[str]:
    return [w for ws in warnings for w in ws]


def _combo_row(cid: str, b: Mapping | None, a: Mapping | None) -> dict:
    return {
        "id": cid, "aspect": (b or a)["aspect"],
        "warnings_before": None if b is None else len(_flat(b["warnings"])),
        "warnings_after": None if a is None else len(_flat(a["warnings"])),
        "metrics_before": None if b is None else combo_metrics(b["metrics"]),
        "metrics_after": None if a is None else combo_metrics(a["metrics"]),
        "files_before": None if b is None else list(b["files"]),
        "files_after": None if a is None else list(a["files"]),
        "escalations_after": [] if a is None else list(a["escalations"]),
    }


def _slide_lint(errors: Sequence[str], i: int) -> list[str]:
    return [e for e in errors if e.startswith(f"slide[{i}]")]


def _voice_row(before: Sequence[Mapping] | None, after: Sequence[Mapping] | None,
               lint_b: list[str] | None, lint_a: list[str] | None) -> dict:
    n = max(len(before or ()), len(after or ()))

    def at(slides, i, key):
        return slides[i][key] if slides is not None and i < len(slides) else None

    slides = [{
        "headline_before": at(before, i, "headline"), "headline_after": at(after, i, "headline"),
        "body_before": at(before, i, "body"), "body_after": at(after, i, "body"),
        "lint_before": None if lint_b is None else _slide_lint(lint_b, i),
        "lint_after": None if lint_a is None else _slide_lint(lint_a, i),
    } for i in range(n)]
    return {"slides": slides, "lint_before": lint_b, "lint_after": lint_a}


def _kinds(combos: Iterable[Mapping], key: str) -> dict[str, int]:
    c = Counter(kind(w) for r in combos if r[key] is not None for w in r[key])
    return dict(sorted(c.items()))


def failed_voices(after: Mapping) -> list[dict]:
    """after run.json voices 중 생성/재생성이 실패한 말투와 그 사유 (스펙 5.2: 실패 말투도 보고서에 남긴다)."""
    out: list[dict] = []
    for v, e in (after.get("voices") or {}).items():
        if not e.get("ok", True):
            out.append({"voice": v, "stage": "generate", "attempts": e.get("attempts"),
                        "errors": list(e.get("errors") or [])})
        regen = e.get("regen")
        if regen is not None and not regen.get("ok", True):
            out.append({"voice": v, "stage": "regen", "attempts": regen.get("attempts"),
                        "errors": list(regen.get("errors") or [])})
    return out


def build(before: Mapping, after: Mapping, app: Mapping, facts: Sequence[Fact], *,
          before_voices: Mapping[str, Sequence[Mapping]] | None = None,
          after_voices: Mapping[str, Sequence[Mapping]] | None = None) -> dict:
    """전/후 run 문서(dict)와 카피로 리포트 dict 를 만든다. 입력은 바꾸지 않는다.
    한쪽에만 있는 조합·말투는 없는 쪽을 None 으로 두고 버리지 않는다."""
    bmap = {c["id"]: c for c in before["combos"]}
    amap = {c["id"]: c for c in after["combos"]}
    ids = [*bmap, *(i for i in amap if i not in bmap)]
    combos = [_combo_row(i, bmap.get(i), amap.get(i)) for i in ids]

    bv, av = dict(before_voices or {}), dict(after_voices or {})
    nums = facts_numbers(facts)

    def lint(slides):
        return None if slides is None else lint_slides(
            slides, screens=app["screens"], facts_numbers=nums, app_name=app["name"], register=app["register"])

    names = [*bv, *(v for v in av if v not in bv)]
    voices = {v: _voice_row(bv.get(v), av.get(v), lint(bv.get(v)), lint(av.get(v))) for v in names}

    # 합계는 양쪽에 모두 있는 조합만 센다 (한쪽에만 있는 조합이 전후 비교를 왜곡하지 않게)
    common = [i for i in bmap if i in amap]
    all_b = [bmap[i] for i in common]
    all_a = [amap[i] for i in common]
    return {
        "app": after.get("app") or before.get("app"),
        "combos": combos,
        "voices": voices,
        "failed_voices": failed_voices(after),
        "totals": {
            "combos_common": len(common),
            "combos_before_only": len(bmap) - len(common),
            "combos_after_only": len(amap) - len(common),
            "warnings_before": sum(len(_flat(c["warnings"])) for c in all_b),
            "warnings_after": sum(len(_flat(c["warnings"])) for c in all_a),
            "kinds_before": dict(sorted(Counter(kind(w) for c in all_b for w in _flat(c["warnings"])).items())),
            "kinds_after": dict(sorted(Counter(kind(w) for c in all_a for w in _flat(c["warnings"])).items())),
        },
        "run_info": {
            "provider": after.get("provider"), "model": after.get("model"),
            "llm_calls": after.get("llm_calls"), "regenerations": after.get("regenerations"),
            "fixes_applied": after.get("fixes_applied"), "escalated": after.get("escalated"),
            "seconds_after": after.get("seconds"), "seconds_before": before.get("seconds"),
        },
        "limits": LIMITS,
    }


# --- 파일 입력 ---

def load_after_voices(work_dir: Path, app_id: str) -> dict[str, list[dict]]:
    """work/<app>/copy.yaml 의 생성 카피. 재생성된 말투는 재생성본이 우선. 파일이 없으면 FileNotFoundError."""
    doc = yaml.safe_load((Path(work_dir) / app_id / "copy.yaml").read_text(encoding="utf-8")) or {}
    return {**(doc.get("voices") or {}), **(doc.get("regenerated") or {})}


# --- HTML ---

_CSS = """
body{font-family:-apple-system,'Apple SD Gothic Neo','Noto Sans KR',sans-serif;margin:24px;color:#222;background:#fff}
h1,h2,h3{margin:24px 0 8px}table{border-collapse:collapse;margin:8px 0;font-size:14px}
th,td{border:1px solid #ccc;padding:4px 8px;vertical-align:top;text-align:left}th{background:#f3f3f3}
.none{color:#999}.bad{color:#b00020}.side{display:flex;gap:12px;margin:8px 0;align-items:flex-start}
.side figure{margin:0}.side img,.side video{max-width:360px;height:auto;border:1px solid #ddd}
figcaption{font-size:12px;color:#555}.limits{margin-top:24px;padding:8px;background:#fff8e1}
pre{white-space:pre-wrap;margin:0;font:inherit}
@media(prefers-color-scheme:dark){body{background:#111;color:#eee}th{background:#222}th,td{border-color:#444}
.limits{background:#332b00}.side img,.side video{border-color:#444}}
"""


def _e(value) -> str:
    return html.escape(str(value))


def _val(value) -> str:
    return f'<span class="none">{MISSING}</span>' if value is None else _e(value)


def _lines(items: Sequence[str] | None) -> str:
    if items is None:
        return f'<span class="none">{MISSING}</span>'
    return "<br>".join(_e(i) for i in items) if items else "-"


def _rel(base: Path, files_dir: Path, name: str) -> str:
    return Path(os.path.relpath(Path(files_dir) / name, base.parent)).as_posix()


def _media(files: Sequence[str] | None, i: int, aspect: str, d: Path, path: Path, label: str) -> str:
    if files is None:
        return f'<figure><figcaption>{label}: <span class="none">{MISSING}</span></figcaption></figure>'
    if aspect == "9:16":
        src = _rel(path, d, files[0])
        return (f'<figure><video controls preload="none" src="{_e(src)}"></video>'
                f'<figcaption>{label}</figcaption></figure>')
    if i >= len(files):
        return f'<figure><figcaption>{label}: <span class="none">{MISSING}</span></figcaption></figure>'
    return (f'<figure><img loading="lazy" src="{_e(_rel(path, d, files[i]))}" alt="{_e(label)}">'
            f'<figcaption>{label} {i + 1}</figcaption></figure>')


_METRIC_LABELS = (("visible_height_pct", "노출 높이(%)"), ("empty_band_pct", "빈 구간(%)"),
                  ("min_screen_scale", "배율"), ("contrast_min", "대비 최저"))


def _metric_cells(m: Mapping | None, key: str) -> str:
    return f"<td>{_val(None if m is None else m[key])}</td>"


def render_html(report: Mapping, before_dir: Path, after_dir: Path, path: Path) -> str:
    t, info = report["totals"], report["run_info"]
    head = "".join(f"<th>{l} 전</th><th>{l} 후</th>" for _, l in _METRIC_LABELS)
    rows = "".join(
        f'<tr class="combo" data-id="{_e(c["id"])}"><td>{_e(c["id"])}</td>'
        f'<td>{_val(c["warnings_before"])}</td><td>{_val(c["warnings_after"])}</td>'
        + "".join(_metric_cells(c["metrics_before"], k) + _metric_cells(c["metrics_after"], k)
                  for k, _ in _METRIC_LABELS)
        + "</tr>" for c in report["combos"])
    kinds = lambda d: ", ".join(f"{_e(k)} {n}" for k, n in d.items()) or "-"  # noqa: E731
    info_rows = "".join(f"<tr><th>{_e(k)}</th><td>{_val(v)}</td></tr>" for k, v in (
        ("모델 백엔드", info["provider"]), ("모델", info["model"]), ("모델 호출 수", info["llm_calls"]),
        ("재생성 횟수", info["regenerations"]), ("자동 수정 횟수", info["fixes_applied"]),
        ("사람에게 올린 항목", info["escalated"]), ("소요 시간 전(초)", info["seconds_before"]),
        ("소요 시간 후(초)", info["seconds_after"])))

    copy_parts = []
    for v, row in report["voices"].items():
        body = "".join(
            f"<tr><td>{i + 1}</td><td><pre>{_val(s['headline_before'])}\n{_val(s['body_before'])}</pre></td>"
            f"<td><pre>{_val(s['headline_after'])}\n{_val(s['body_after'])}</pre></td>"
            f"<td>{_lines(s['lint_before'])}</td><td>{_lines(s['lint_after'])}</td></tr>"
            for i, s in enumerate(row["slides"]))
        extra = ""
        for label, key in (("전", "lint_before"), ("후", "lint_after")):
            deck = [e for e in (row[key] or []) if not e.startswith("slide[")]
            if deck:
                extra += f'<p class="bad">카피 {label} 전체 위반: {_lines(deck)}</p>'
        copy_parts.append(f"<h3>말투 {_e(v)}</h3>{extra}<table><tr><th>장</th><th>기존 카피</th><th>생성 카피</th>"
                          f"<th>lint 전</th><th>lint 후</th></tr>{body}</table>")

    side_parts = []
    for c in report["combos"]:
        n = 1 if c["aspect"] == "9:16" else max(len(c["files_before"] or ()), len(c["files_after"] or ()), 1)
        figs = "".join('<div class="side">'
                       + _media(c["files_before"], i, c["aspect"], before_dir, path, "전")
                       + _media(c["files_after"], i, c["aspect"], after_dir, path, "후") + "</div>"
                       for i in range(n))
        side_parts.append(f'<h3>{_e(c["id"])}</h3>{figs}')

    failed_html = "" if not report["failed_voices"] else (
        '<h2>생성 실패 말투</h2><table><tr><th>말투</th><th>단계</th><th>시도</th><th>사유</th></tr>'
        + "".join(f'<tr class="failed"><td>{_e(f["voice"])}</td><td>{_e(f["stage"])}</td>'
                  f'<td>{_val(f["attempts"])}</td><td>{_lines(f["errors"])}</td></tr>'
                  for f in report["failed_voices"]) + "</table>")

    return (f'<!doctype html><html lang="ko"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{_e(report["app"])} 전후 비교</title><style>{_CSS}</style></head><body>'
            f'<h1>{_e(report["app"])} 전후 비교</h1>'
            f'<h2>합계</h2><table><tr><th></th><th>경고 수</th><th>종류별</th></tr>'
            f'<tr><th>전(기존 구조)</th><td>{t["warnings_before"]}</td><td>{kinds(t["kinds_before"])}</td></tr>'
            f'<tr><th>후(자동 구조)</th><td>{t["warnings_after"]}</td><td>{kinds(t["kinds_after"])}</td></tr></table>'
            f'<p>공통 조합 {t["combos_common"]}개 기준 합계. '
            f'전에만 있는 조합 {t["combos_before_only"]}개, 후에만 있는 조합 {t["combos_after_only"]}개는 합계에서 뺐다.</p>'
            f'{failed_html}'
            f'<h2>실행 정보</h2><table>{info_rows}</table>'
            f'<h2>조합별 지표</h2><table><tr><th>조합</th><th>경고 전</th><th>경고 후</th>{head}</tr>{rows}</table>'
            f'<h2>카피</h2>{"".join(copy_parts)}'
            f'<h2>나란히 보기 (전 | 후)</h2>{"".join(side_parts)}'
            f'<p class="limits">{_e(report["limits"])}</p></body></html>')


def write_html(report: Mapping, before_dir: Path, after_dir: Path, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_html(report, Path(before_dir), Path(after_dir), path), encoding="utf-8")
    return path
