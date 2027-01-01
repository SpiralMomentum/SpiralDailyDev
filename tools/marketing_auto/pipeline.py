"""run 파이프라인: 카피 생성 -> 템플릿 정리(normalize) -> 조합별 자동 수정 -> (R6 이면 말투 재생성 1회) -> 렌더 -> run.json.

순수 함수(조합 고르기, 재생성 사유, run.json 조립)와 부수효과(모델 호출, 측정, 렌더, 파일 쓰기)를 나눈다.
결과 dict 는 run.json 내용과 같고, `seconds` 를 빼면 같은 입력에 대해 항상 같다.
"""
from __future__ import annotations

import dataclasses
import json
import shutil
import time
from pathlib import Path
from typing import Callable, Iterable, Mapping, Sequence

import yaml

from marketing_auto.autofix.loop import ComboKey, ComboResult, apply_profile, build_preset, fix_combo, measure_all
from marketing_auto.autofix.rules import Escalate
from marketing_auto.bridge import MARKETING_DIR, STYLES, kind, load_app, motion_for, render_to_files, render_video, shots_of
from marketing_auto.copygen.generate import VoiceResult, generate_copy, generate_voice
from marketing_auto.inputs import Fact, combos_for, existing_voices, load_facts, load_voice_defs, video_combos
from marketing_auto.llm import Provider
from marketing_auto.normalize import normalize, strip_focus
from marketing_auto.styles import AUTO_STYLES

ASSETS_DIR = MARKETING_DIR / "assets"
OVERFLOW = "caption_overflow"
R6_ATTEMPTS = 1  # 스펙 5.6: 재생성은 1회
R6_REGEN_FAILED = "R6 캡션 넘침: 카피 재생성이 lint 를 통과하지 못함"
R6_STILL = "R6 캡션 넘침: 카피 재생성 후에도 남음"
R6_NO_SLIDE = "R6 캡션 넘침: 넘친 장을 찾지 못해 재생성하지 않음"

Log = Callable[[str], None]


def _quiet(_: str) -> None:
    pass


class CountingProvider:
    """바깥 호출 수를 센다(캐시 적중 포함). 응답은 그대로 넘긴다."""

    def __init__(self, inner: Provider):
        self.inner = inner
        self.name = inner.name
        self.model = inner.model
        self.calls = 0

    def generate(self, messages: list[dict], schema: dict) -> str:
        self.calls += 1
        return self.inner.generate(messages, schema)


@dataclasses.dataclass(frozen=True)
class Plan:
    """한 조합을 그리는 데 필요한 것: 장, 크롭이 더해진 프로필, 스타일, 스크린샷."""
    slides: tuple[dict, ...]
    app: Mapping
    style: Mapping
    shots: tuple[Path, ...]


Planner = Callable[[ComboKey, Sequence[dict]], Plan]


def make_planner(app: Mapping, facts: Sequence[Fact], shots: Sequence[Path], plain: Sequence[Path] | None) -> Planner:
    """plain(초점 정보 없는 사본)이 있으면 템플릿 정리를 하고, None 이면 모델이 낸 그대로 쓴다."""
    def raw(key: ComboKey, slides: Sequence[dict]) -> Plan:
        return Plan(tuple(slides), app, STYLES[key.style], tuple(shots))

    def planned(key: ComboKey, slides: Sequence[dict]) -> Plan:
        done, prof, style = normalize(slides, app, facts, shots, plain, AUTO_STYLES[key.style], key.aspect)
        return Plan(done, prof, style, tuple(plain))
    return raw if plain is None else planned


def _fix(key: ComboKey, plan: Plan) -> ComboResult:
    return fix_combo(key, plan.slides, plan.app, plan.shots, style=plan.style)


# --- 입력 ---

def load_inputs(app_id: str) -> tuple[dict, tuple[Fact, ...], dict[str, str]]:
    """(앱 프로필, 사실, {생성할 말투: 설명}). 말투 이름은 기존 카피, 설명은 voices.yaml."""
    app = load_app(app_id)
    defs = load_voice_defs()
    names = list(existing_voices(app))
    missing = [n for n in names if n not in defs]
    if missing:
        raise ValueError(f"voices.yaml 에 말투 설명이 없음: {', '.join(missing)}")
    return app, load_facts(app_id), {n: defs[n] for n in names}


def select_combos(declared: Sequence[tuple[str, str]], available: Sequence[tuple[str, str]],
                  only: Sequence[tuple[str, str]] | None) -> list[tuple[str, str]]:
    """available(생성 성공한 말투의 조합) 중 only 에 있는 것만, available 순서대로.
    only 의 항목이 declared(모든 말투의 조합)에 없으면 ValueError."""
    if only is None:
        return list(available)
    wanted = {tuple(o) for o in only}
    unknown = sorted(f"{v}:{s}" for v, s in wanted - {tuple(c) for c in declared})
    if unknown:
        raise ValueError(f"알 수 없는 조합: {', '.join(unknown)}")
    return [c for c in available if tuple(c) in wanted]


def combo_keys(combos: Sequence[tuple[str, str]]) -> list[ComboKey]:
    """1:1 은 전부, 9:16 은 앞 2개."""
    return ([ComboKey(v, s, "1:1") for v, s in combos]
            + [ComboKey(v, s, "9:16") for v, s in video_combos(combos)])


# --- R6 재생성 (순수) ---

def overflow_slides(res: ComboResult) -> list[int]:
    return [i for i, ws in enumerate(res.warnings) if any(kind(w) == OVERFLOW for w in ws)]


def regen_errors(indices: Iterable[int]) -> list[str]:
    return [f"slide[{i}] 캡션 영역 초과, 더 짧게" for i in sorted(set(indices))]


def with_r6_escalations(res: ComboResult, reason: str) -> ComboResult:
    """캡션 넘침이 남은 장마다 R6 보고를 덧붙인 새 결과."""
    extra = tuple(Escalate("R6", i, next(w for w in res.warnings[i] if kind(w) == OVERFLOW), reason)
                  for i in overflow_slides(res))
    return dataclasses.replace(res, escalations=res.escalations + extra)


# --- run.json 조립 (순수) ---

def _jsonable(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


def voice_entry(r: VoiceResult) -> dict:
    return {"attempts": r.attempts, "ok": r.slides is not None, "errors": list(r.errors)}


def combo_entry(key: ComboKey, res: ComboResult, initial: Sequence[Mapping], files: Sequence[str]) -> dict:
    """warnings_initial 은 모델이 낸 카피 그대로 쟀을 때, warnings 는 정리와 수정을 거친 뒤의 값이다."""
    return {
        "id": key.id, "aspect": key.aspect, "files": list(files), "slides": list(res.slides),
        "fixes": list(res.fixes), "escalations": [dataclasses.asdict(e) for e in res.escalations],
        "warnings_initial": [list(r["warnings"]) for r in initial],
        "metrics_initial": [r["metrics"] for r in initial],
        "warnings": [list(w) for w in res.warnings], "metrics": list(res.metrics),
    }


def build_run_doc(app_id: str, provider: Provider, voices: Mapping[str, VoiceResult],
                  regens: Mapping[str, VoiceResult], combos: Sequence[dict], videos: Sequence[str],
                  llm_calls: int, seconds: float) -> dict:
    voice_doc = {v: {**voice_entry(r), **({"regen": voice_entry(regens[v])} if v in regens else {})}
                 for v, r in voices.items()}
    ok = bool(combos) and all(r.slides is not None for r in voices.values()) \
        and not any(any(c["warnings"]) for c in combos)
    return _jsonable({
        "app": app_id, "provider": provider.name, "model": provider.model,
        "voices": voice_doc, "combos": list(combos), "videos": list(videos),
        "llm_calls": llm_calls, "regenerations": len(regens),
        "fixes_applied": sum(len(c["fixes"]) for c in combos),
        "escalated": sum(len(c["escalations"]) for c in combos),
        "seconds": seconds, "ok": ok,
    })


def copy_doc(voices: Mapping[str, Sequence[dict]], combos: Sequence[tuple[str, str]],
             regenerated: Mapping[str, Sequence[dict]]) -> dict:
    doc = {"voices": {v: list(s) for v, s in voices.items()}, "combos": [list(c) for c in combos]}
    return {**doc, "regenerated": {v: list(s) for v, s in regenerated.items()}} if regenerated else doc


# --- 부수효과 ---

def _write_yaml(path: Path, doc: Mapping) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(_jsonable(doc), allow_unicode=True, sort_keys=False), encoding="utf-8")


def _write_fixes(path: Path, results: Mapping[ComboKey, ComboResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"combo": k.id, **f}, ensure_ascii=False) for k, r in results.items() for f in r.fixes]
    path.write_text("".join(f"{x}\n" for x in lines), encoding="utf-8")


def _fresh_dir(path: Path) -> Path:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)
    return path


def _regen(provider: Provider, app: Mapping, voice: str, desc: str, facts: Sequence[Fact],
           affected: Mapping[ComboKey, ComboResult], planner: Planner) -> tuple[VoiceResult | None, dict, dict]:
    """말투 하나를 넘친 장 정보와 함께 1회 재생성하고, 그 말투의 요청 조합만 다시 고친다.
    재생성이 실패하거나 다시 넘치면 R6 보고를 덧붙인다.
    넘친 장을 찾지 못하면(고칠 점 없음) 재생성하지 않고 (None, R6 보고 slide=-1, {}) 을 돌려준다.
    셋째 값은 새 카피로 다시 만든 조합별 Plan."""
    errors = regen_errors(i for r in affected.values() for i in overflow_slides(r))
    if not errors:
        return None, {k: dataclasses.replace(r, escalations=r.escalations + (Escalate("R6", -1, "", R6_NO_SLIDE),))
                      for k, r in affected.items()}, {}
    vr = generate_voice(provider, app, voice, desc, facts, initial_errors=errors,
                        max_attempts=R6_ATTEMPTS)
    if vr.slides is None:
        return vr, {k: with_r6_escalations(r, R6_REGEN_FAILED) for k, r in affected.items()}, {}
    plans = {k: planner(k, vr.slides) for k in affected}
    refixed = {k: _fix(k, p) for k, p in plans.items()}
    return vr, {k: with_r6_escalations(r, R6_STILL) if r.regen_requested else r for k, r in refixed.items()}, plans


def _render(key: ComboKey, res: ComboResult, plan: Plan, after: Path) -> list[str]:
    shots = plan.shots
    preset = build_preset(key, res.slides, apply_profile(plan.app, res.profile_add), plan.style)
    if key.aspect == "9:16":
        out = after / f"{key.id}.mp4"
        render_video(preset, shots, ASSETS_DIR, out, motion_for(preset))
        return [out.name]
    return [row["file"] for row in render_to_files(preset, shots, after, ASSETS_DIR)]


def generate_voices(provider: Provider, app_id: str) -> dict[str, VoiceResult]:
    """카피만 생성한다 (`copy` 명령)."""
    app, facts, descs = load_inputs(app_id)
    return generate_copy(provider, app, descs, facts)


def check_inputs(app_id: str, only: Sequence[tuple[str, str]] | None = None
                 ) -> tuple[dict, tuple[Fact, ...], dict[str, str], list[tuple[str, str]]]:
    """입력 단계: (앱 프로필, 사실, 말투 설명, 모든 말투의 조합). --only 가 틀리면 여기서 ValueError."""
    app, facts, descs = load_inputs(app_id)
    declared = combos_for(app, descs, only)
    select_combos(declared, declared, only)
    return app, facts, descs, declared


def run(app_id: str, provider: Provider, out_dir: Path, work_dir: Path, *,
        only: Sequence[tuple[str, str]] | None = None, log: Log = _quiet, plan: bool = True) -> dict:
    """앱 하나의 소재를 만든다. 반환값 = out/<app>/after/run.json 내용.
    plan=False 면 템플릿 정리(normalize)를 건너뛰고 모델이 낸 그대로 배치한다 (비교용)."""
    t0 = time.monotonic()
    app, facts, descs, declared = check_inputs(app_id, only)  # 모델을 부르기 전에 입력 오류를 낸다
    counter = CountingProvider(provider)

    log(f"카피 생성: {', '.join(descs)}")
    voices = generate_copy(counter, app, descs, facts)
    slides = {v: r.slides for v, r in voices.items() if r.slides is not None}
    combos = select_combos(declared, combos_for(app, slides, only), only)
    work = Path(work_dir) / app_id
    _write_yaml(work / "copy.yaml", copy_doc(slides, combos, {}))

    keys = combo_keys(combos)
    shots = shots_of(app)
    initial = {k: measure_all(build_preset(k, slides[k.voice], app), shots) for k in keys}
    planner = make_planner(app, facts, shots, strip_focus(shots, work / "shots") if plan else None)
    plans: dict[ComboKey, Plan] = {}
    results: dict[ComboKey, ComboResult] = {}
    for k in keys:
        log(f"수정: {k.id}")
        plans = {**plans, k: planner(k, slides[k.voice])}
        results = {**results, k: _fix(k, plans[k])}

    regens: dict[str, VoiceResult] = {}
    for v in slides:
        affected = {k: r for k, r in results.items() if k.voice == v and r.regen_requested}
        if affected:
            log(f"재생성: {v}")
            vr, updated, replanned = _regen(counter, app, v, descs[v], facts, affected, planner)
            regens = {**regens, v: vr} if vr is not None else regens
            results, plans = {**results, **updated}, {**plans, **replanned}
    if any(r.slides is not None for r in regens.values()):
        _write_yaml(work / "copy.yaml",
                    copy_doc(slides, combos, {v: r.slides for v, r in regens.items() if r.slides is not None}))

    after = _fresh_dir(Path(out_dir) / app_id / "after")
    entries = []
    for k in keys:
        log(f"렌더: {k.id}")
        entries.append(combo_entry(k, results[k], initial[k], _render(k, results[k], plans[k], after)))
    videos = [f for e in entries if e["aspect"] == "9:16" for f in e["files"]]
    _write_fixes(work / "fixes.jsonl", results)

    doc = build_run_doc(app_id, provider, voices, regens, entries, videos, counter.calls,
                        round(time.monotonic() - t0, 2))
    (after / "run.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return doc
