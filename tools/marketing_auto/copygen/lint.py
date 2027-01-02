"""모델이 만든 카피의 규칙 검사. 순수 함수만 둔다. 위반 사유 목록이 비면 통과."""
from __future__ import annotations

import re
from typing import Mapping, Sequence

SLIDE_COUNT = 4
MAX_HEADLINE_LINES = 2
MAX_LINE_CHARS = 18
MAX_EMPHASIS = 1
MAX_SIDE_BY_SIDE = 2
MAX_SCREENS_TOTAL = 3

BANNED = (
    "최고", "1위", "가장", "최초", "유일", "완벽", "혁신", "압도",
    "더 빠른", "더 쉬운", "더 편한", "사용자들", "후기", "리뷰",
    "만족도", "별점", "다운로드",
)
_HONORIFIC_BAD_RE = re.compile(r"(니다|니까|냐|[었았했였겠]다|[는한된]다|있다|없다|이다|같다|싶다)$")
_APP_NAME = "{{app.name}}"

_NATIVE = {"하나": 1, "둘": 2, "셋": 3, "넷": 4, "다섯": 5, "여섯": 6,
           "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
_DET = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6,
        "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
_DET_RE = re.compile(r"(한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s?(?:개|번|가지|칸|장|마리|명|줄|등)")
_NATIVE_RE = re.compile(
    r"(?<![가-힣])(하나|둘|셋|넷|다섯|여섯|일곱|여덟|아홉|열)"
    r"(?=$|[^가-힣]|(?:만|은|는|이|가|를|도|로|의|에|와|과|라도|부터|까지|뿐이에요|뿐이요|뿐|씩|째|예요|이에요|이요)(?![가-힣]))")
_DIGIT_RE = re.compile(r"\d+")
_STRIP_RE = re.compile(r"[\[\]\s.,!?~…·:;\"'“”‘’()\-]+")


WEB_BANNED = {"앱": r"(?<![가-힣])앱", "설치": "설치"}      # 낱말 -> 찾는 식

def numbers_in(text: str) -> frozenset[int]:
    """본문에서 숫자(아라비아·고유어)를 정수 집합으로 뽑는다."""
    found = {int(m) for m in _DIGIT_RE.findall(text)}
    found |= {_DET[m.group(1)] for m in _DET_RE.finditer(text)}
    found |= {_NATIVE[m.group(1)] for m in _NATIVE_RE.finditer(text)}
    return frozenset(found)


def _visible(line: str, app_name: str) -> str:
    return line.replace("[[", "").replace("]]", "").replace(_APP_NAME, app_name)


def _name_variant_re(app_name: str) -> re.Pattern | None:
    """앱 이름 글자 사이에 공백·구두점을 허용해 변형 표기까지 잡는 패턴."""
    chars = [c for c in app_name if not _STRIP_RE.fullmatch(c)]
    if not chars:
        return None
    return re.compile(r"[\s,.·\-]*".join(re.escape(c) for c in chars), re.IGNORECASE)


def _app_name_errors(i: int, text: str, app_name: str) -> list[str]:
    """앱 이름은 {{app.name}} 또는 프로필 name 과 정확히 일치해야 한다 (스펙 5.3)."""
    errs = [f"slide[{i}]: 앱 이름 토큰 '{t}' 는 {_APP_NAME} 만 허용"
            for t in dict.fromkeys(re.findall(r"\{\{[^}]*\}\}", text)) if t != _APP_NAME]
    pat = _name_variant_re(app_name)
    if pat is not None:
        for m in pat.finditer(text.replace(_APP_NAME, app_name)):
            if m.group(0) != app_name:
                errs.append(f"slide[{i}]: 앱 이름 표기 '{m.group(0)}' 가 '{app_name}' 와 정확히 일치하지 않음")
    return errs


def _leak_errors(i: int, text: str, screens: Mapping[str, Mapping]) -> list[str]:
    """프롬프트에만 쓰는 화면 이름이 카피에 새어 나왔는가 (예: '화면: pick')."""
    names = [n for n in screens if re.search(rf"(?<![A-Za-z0-9_]){re.escape(n)}(?![A-Za-z0-9_])", text)]
    label = ["화면:"] if re.search(r"화면\s?:", text) else []
    return [f"slide[{i}]: 프롬프트의 화면 이름 '{w}' 를 문구에 쓰지 않는다" for w in [*label, *names]]


def web_errors(slides: Sequence[Mapping]) -> list[str]:
    """웹 서비스 카피에 앱 전용 낱말이 있는가."""
    found = [(i, w) for i, s in enumerate(slides) for w, p in WEB_BANNED.items()
             if re.search(p, f"{s.get('headline') or ''} {s.get('body') or ''}")]
    return [f"{i}번 장: 웹사이트이므로 '{w}' 은 쓰지 않는다" for i, w in found]


def _as_list(value) -> list[str]:
    if value is None:
        return []
    return [value] if isinstance(value, str) else list(value)


def _format_errors(i: int, slide: Mapping) -> list[str]:
    """필드 타입 검사. 모델이 낸 엉뚱한 값이 재시도 루프를 죽이지 않게 사유로 돌려준다."""
    errs: list[str] = []
    for key in ("headline", "body"):
        if not isinstance(slide[key], str):
            errs.append(f"slide[{i}].{key}: 필드 형식 문자열이어야 함")
    screen = slide["screen"]
    if not (isinstance(screen, str) or _is_str_list(screen)):
        errs.append(f"slide[{i}].screen: 필드 형식 문자열 또는 문자열 목록이어야 함")
    if "with" in slide and slide["with"] is not None and not _is_str_list(slide["with"]):
        errs.append(f"slide[{i}].with: 필드 형식 문자열 목록이어야 함")
    return errs


def _is_str_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _lint_slide(i: int, slide: Mapping, screens: Mapping[str, Mapping],
                facts: frozenset[int], app_name: str, register: str) -> list[str]:
    if not isinstance(slide, Mapping):
        return [f"slide[{i}]: 필드 형식 객체여야 함"]
    errs: list[str] = []
    for key in ("headline", "body", "screen"):
        if key not in slide:
            errs.append(f"slide[{i}].{key}: 필드 누락")
    if errs:
        return errs
    errs = _format_errors(i, slide)
    if errs:
        return errs
    head, body = slide["headline"], slide["body"]

    if len(head.split("\n")) > MAX_HEADLINE_LINES:
        errs.append(f"slide[{i}].headline: 줄 수 {len(head.split(chr(10)))} > {MAX_HEADLINE_LINES}")

    for field, text in (("headline", head), ("body", body)):
        for line in text.split("\n"):
            n = len(_visible(line, app_name))
            if n > MAX_LINE_CHARS:
                errs.append(f"slide[{i}].{field}: 한 줄 {n}자 > {MAX_LINE_CHARS}자")
            if register == "honorific":
                core = _STRIP_RE.sub("", _visible(line, app_name))
                if core and _HONORIFIC_BAD_RE.search(core):
                    errs.append(f"slide[{i}].{field}: 말투 위반 '{line}'")

    joined = head + "\n" + body
    if joined.count("[[") != joined.count("]]"):
        errs.append(f"slide[{i}]: 강조 [[ ]] 짝이 맞지 않음")
    elif joined.count("[[") > MAX_EMPHASIS:
        errs.append(f"slide[{i}]: 강조 {joined.count('[[')}개 > {MAX_EMPHASIS}개")

    expanded = joined.replace(_APP_NAME, app_name)
    for word in BANNED:
        if word in expanded:
            errs.append(f"slide[{i}]: 금지어 '{word}'")

    errs.extend(_app_name_errors(i, joined, app_name))
    errs.extend(_leak_errors(i, joined, screens))

    shown = _as_list(slide["screen"])
    if not shown:
        errs.append(f"slide[{i}].screen: 화면 목록이 비어 있음")
    extra = _as_list(slide.get("with"))
    for name in shown + extra:
        if name not in screens:
            errs.append(f"slide[{i}].screen: 화면 '{name}' 없음")
    if len(shown) > MAX_SIDE_BY_SIDE:
        errs.append(f"slide[{i}].screen: 화면 나란히 {len(shown)} > {MAX_SIDE_BY_SIDE}")
    if len(shown) + len(extra) > MAX_SCREENS_TOTAL:
        errs.append(f"slide[{i}].screen: 화면 합계 {len(shown) + len(extra)} > {MAX_SCREENS_TOTAL}")

    nums = numbers_in(expanded)
    for n in sorted(nums - facts):
        errs.append(f"slide[{i}]: 숫자 {n} 가 사실 목록에 없음")
    return errs


def lint_slides(slides: Sequence[Mapping], *, screens: Mapping[str, Mapping],
                facts_numbers: frozenset[int], app_name: str, register: str) -> list[str]:
    """카피 슬라이드 목록을 검사해 위반 사유 문자열 목록을 돌려준다."""
    errs: list[str] = []
    if len(slides) != SLIDE_COUNT:
        errs.append(f"장 수 {len(slides)} != {SLIDE_COUNT}")
    for i, s in enumerate(slides):
        errs.extend(_lint_slide(i, s, screens, facts_numbers, app_name, register))
    return errs
