"""CLI. 실행: python3 tools/marketing_auto <cmd>. stdout 은 JSON 한 줄, 로그는 stderr.

종료 코드: 0 경고 없음 / 1 경고 남음(산출물 있음), 모델 실행 오류, 실행 중 그 밖의 예외
/ 2 입력 단계(설정, 프로필, 사실, fixture, --only) 오류 또는 모델 사용 불가. 어느 경우든 stdout 은 JSON 한 줄.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse  # noqa: E402
import dataclasses  # noqa: E402
import json  # noqa: E402
import traceback  # noqa: E402
from typing import Callable  # noqa: E402

import yaml  # noqa: E402

import marketing_auto.bridge  # noqa: E402,F401
from marketing_auto import pipeline  # noqa: E402
from marketing_auto.bridge import OUT_DIR, WORK_DIR, load_app  # noqa: E402
from marketing_auto.config import load_config  # noqa: E402
from marketing_auto.compare import baseline, report as compare_report  # noqa: E402
from marketing_auto.inputs import existing_voices, voice_names  # noqa: E402
from marketing_auto.llm import FixtureProvider, Provider, ProviderUnavailable, make_provider  # noqa: E402
from marketing_auto.web.shoot import check_url, shoot  # noqa: E402
from marketing_auto.web.sites import is_web, site_dir  # noqa: E402

COMMANDS = ("run", "copy", "compare", "shoot")
LLMS = ("fixture", "command", "ollama")
INPUT_ERRORS = (ValueError, OSError, KeyError, yaml.YAMLError)  # 입력 단계에서만 쓴다


def _add_llm_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--app", required=True)
    p.add_argument("--llm", choices=LLMS, help="기본값: MKT_AUTO_LLM")
    p.add_argument("--model", help="기본값: MKT_AUTO_MODEL")
    p.add_argument("--fixture", type=Path, help="--llm fixture 응답. yaml {말투: [4장]}")
    p.add_argument("--work", type=Path, default=WORK_DIR, help=argparse.SUPPRESS)


def _add_raw_layout(p: argparse.ArgumentParser) -> None:
    p.add_argument("--raw-layout", action="store_true",
                   help="템플릿 정리를 끄고 모델이 고른 화면과 줄바꿈을 그대로 쓴다 (비교용)")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="marketing_auto", description="마케팅 소재 자동 생성 파이프라인")
    sub = p.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="카피 생성 -> 자동 수정 -> 렌더")
    _add_llm_args(run)
    run.add_argument("--only", action="append", metavar="VOICE:STYLE", help="이 1:1 조합만 (여러 번 가능)")
    run.add_argument("--out", type=Path, default=OUT_DIR, help=argparse.SUPPRESS)
    _add_raw_layout(run)
    _add_llm_args(sub.add_parser("copy", help="카피만 생성해 stdout"))
    cmp = sub.add_parser("compare", help="기존 구조 대비 전후 비교 리포트")
    _add_llm_args(cmp)
    cmp.add_argument("--only", action="append", metavar="VOICE:STYLE", help="이 1:1 조합만 (여러 번 가능)")
    cmp.add_argument("--reuse-after", action="store_true", help="out/<app>/after/run.json 을 그대로 쓴다")
    cmp.add_argument("--out", type=Path, default=OUT_DIR, help=argparse.SUPPRESS)
    _add_raw_layout(cmp)
    shoot = sub.add_parser("shoot", help="웹 서비스를 휴대폰과 PC 크기로 촬영")
    shoot.add_argument("--app", required=True, help="sites/ 아래 이름")
    shoot.add_argument("--url", help="처음 찍는 사이트의 주소. 프로필과 촬영 설정 초안을 만든다")
    return p


def parse_only(values: list[str] | None) -> list[tuple[str, str]] | None:
    """['voice:style', ...] -> [(voice, style), ...]. 형식이 틀리면 ValueError."""
    if not values:
        return None
    pairs = [tuple(v.split(":")) for v in values]
    bad = [v for v, p in zip(values, pairs) if len(p) != 2 or not all(p)]
    if bad:
        raise ValueError(f"--only 는 voice:style 형식이어야 한다: {', '.join(bad)}")
    return pairs


def fixture_responses(app_id: str, path: Path) -> list[str]:
    """fixture yaml {말투: [4장]} -> 만들 말투 순서의 응답 JSON 문자열 목록."""
    names = voice_names(load_app(app_id))
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"fixture 는 {{말투: [슬라이드]}} 형식이어야 한다: {path}")
    missing = [n for n in names if n not in data]
    if missing:
        raise ValueError(f"fixture 에 말투가 없음: {', '.join(missing)}")
    return [json.dumps({"slides": data[n]}, ensure_ascii=False) for n in names]


def make(args: argparse.Namespace) -> Provider:
    cfg = load_config()
    cfg = dataclasses.replace(cfg, llm=args.llm or cfg.llm, model=args.model or cfg.model)
    if cfg.llm == "fixture":
        if args.fixture is None:
            raise ValueError("--llm fixture 는 --fixture FILE 이 필요하다")
        return FixtureProvider(fixture_responses(args.app, args.fixture))
    return make_provider(cfg, args.work / "llm_cache")


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _prepare_run(args: argparse.Namespace) -> Callable[[], tuple[dict, int]]:
    """입력 단계(프로필, 사실, fixture, --only 검증). 여기서 난 오류는 입력 오류(2)."""
    only = parse_only(args.only)
    provider = make(args)
    pipeline.check_inputs(args.app, only)

    def execute() -> tuple[dict, int]:
        doc = pipeline.run(args.app, provider, args.out, args.work, only=only, log=_log, plan=not args.raw_layout)
        summary = {k: doc[k] for k in ("ok", "app", "provider", "model", "llm_calls", "regenerations",
                                       "fixes_applied", "escalated", "seconds")}
        run_json = args.out / args.app / "after" / "run.json"
        return {**summary, "combos": len(doc["combos"]), "videos": len(doc["videos"]),
                "warnings": sum(len(w) for c in doc["combos"] for w in c["warnings"]),
                "run_json": str(run_json)}, (0 if doc["ok"] else 1)
    return execute


def _prepare_copy(args: argparse.Namespace) -> Callable[[], tuple[dict, int]]:
    provider = make(args)
    pipeline.check_inputs(args.app)

    def execute() -> tuple[dict, int]:
        results = pipeline.generate_voices(provider, args.app)
        voices = {v: {**pipeline.voice_entry(r), "slides": list(r.slides) if r.slides else None}
                  for v, r in results.items()}
        ok = all(x["ok"] for x in voices.values())
        return {"ok": ok, "app": args.app, "voices": voices}, (0 if ok else 1)
    return execute


def _prepare_compare(args: argparse.Namespace) -> Callable[[], tuple[dict, int]]:
    """입력 단계. --reuse-after 면 모델을 만들지 않고 after 산출물이 있는지 본다(없으면 입력 오류 2)."""
    only = parse_only(args.only)
    after_dir = args.out / args.app / "after"
    if args.reuse_after:
        for f in (after_dir / "run.json", args.work / args.app / "copy.yaml"):
            if not f.is_file():
                raise FileNotFoundError(f"--reuse-after: 파일이 없음: {f}")
        provider = None
    else:
        provider = make(args)
    app, facts, _, _ = pipeline.check_inputs(args.app, only)
    if is_web(app):
        raise ValueError(f"{args.app}: 웹 서비스는 비교할 기존 카피가 없다. run 을 쓴다")

    def execute() -> tuple[dict, int]:
        if provider is not None:
            pipeline.run(args.app, provider, args.out, args.work, only=only, log=_log, plan=not args.raw_layout)
        _log("전(기존 구조) 렌더")
        before = baseline.render_before(args.app, args.out, only=only)
        after = json.loads((after_dir / "run.json").read_text(encoding="utf-8"))
        report = compare_report.build(before, after, app, facts, before_voices=existing_voices(app),
                                      after_voices=compare_report.load_after_voices(args.work, args.app))
        folder = args.out / args.app / "report"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        html_path = compare_report.write_html(report, args.out / args.app / "before", after_dir,
                                              folder / "index.html")
        t = report["totals"]
        return {"ok": True, "report": str(html_path), "warnings_before": t["warnings_before"],
                "warnings_after": t["warnings_after"]}, 0
    return execute


def _prepare_shoot(args: argparse.Namespace) -> Callable[[], tuple[dict, int]]:
    site_dir(args.app)
    if args.url:
        check_url(args.url)
    return lambda: (shoot(args.app, args.url, _log), 0)


def _error(msg: str) -> dict:
    return {"ok": False, "error": msg}


def _dispatch(args: argparse.Namespace) -> tuple[dict, int]:
    """입력 단계 오류 -> 2. 실행 단계: 모델 사용 불가 -> 2, 그 밖의 모든 예외 -> 1 (트레이스백은 stderr)."""
    prepare = {"run": _prepare_run, "copy": _prepare_copy, "compare": _prepare_compare, "shoot": _prepare_shoot}.get(args.cmd)
    if prepare is None:
        return _error("not implemented"), 2
    try:
        execute = prepare(args)
    except ProviderUnavailable as e:
        return _error(str(e)), 2
    except INPUT_ERRORS as e:
        return _error(f"입력 오류: {type(e).__name__}: {e}"), 2
    except Exception as e:  # noqa: BLE001  (stdout JSON 계약 유지)
        traceback.print_exc(file=sys.stderr)
        return _error(f"{type(e).__name__}: {e}"), 2
    try:
        return execute()
    except ProviderUnavailable as e:
        return _error(str(e)), 2
    except RuntimeError as e:
        return _error(f"모델 실행 오류: {e}"), 1
    except Exception as e:  # noqa: BLE001  (stdout JSON 계약 유지)
        traceback.print_exc(file=sys.stderr)
        return _error(f"{type(e).__name__}: {e}"), 1


def main(argv: list[str] | None = None) -> int:
    out, code = _dispatch(build_parser().parse_args(argv))
    print(json.dumps(out, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
