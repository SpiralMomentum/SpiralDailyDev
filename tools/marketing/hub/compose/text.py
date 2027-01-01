"""채널별 문구: 프롬프트, 검사, 템플릿, 생성. generate() 의 모델 호출 외에는 순수 함수."""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import Callable, Mapping, Optional, Sequence

from hub.compose.facts import AppFacts
from hub.compose.profiles import Profile
from marketing_auto.copygen.lint import BANNED, numbers_in
from marketing_auto.llm import Provider, extract_json

MAX_ATTEMPTS = 3
SIMILAR = 0.8
SCHEMA: dict = {"type": "object", "properties": {"title": {"type": "string"}, "text": {"type": "string"},
                                                  "tags": {"type": "array", "items": {"type": "string"}}},
                "required": ["title", "text", "tags"]}
# 사실 목록에 없으면 지어낸 기능으로 본다. 목록 밖의 표현은 잡지 못하므로 사람 승인이 마지막 검사다.
CLAIMS = ("동기화", "백업", "클라우드", "위젯", "공유 기능", "검색", "무료", "유료", "광고", "오프라인", "인공지능", "AI", "다크 모드",
          "로그인", "회원가입", "보안", "암호", "비밀번호", "카테고리", "폴더", "태그 기능", "음성", "구독", "무제한", "실시간", "통계", "추천",
          "알림", "맞춤", "필터", "정렬", "즐겨찾기", "지도", "번역", "스토어", "출시", "업데이트", "안전", "빠르", "빨리", "간편", "효율",
          # 효과·평가: 첫 실측(2027-01-02, qwen3:14b)에서 사실을 부풀린 표현들
          "쉽게", "쉬워", "쉬운", "편리", "편하", "직관", "절약", "도와", "도움", "충분", "복잡함", "딱 맞", "적합", "좋은 앱", "바쁜", "바쁘",
          "부담", "생산성", "최적", "유지보수", "모듈화", "로컬", "사용 경험", "시나리오", "개선해", "앞으로", "만나보세요", "유용", "새로운", "새 기능", "중앙", "가운데", "오른쪽", "왼쪽", "상단", "하단")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")
_FOREIGN = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
_FORMAL = re.compile(r"(니다|니까|다|냐|해라|하라)$")
_PLAIN = re.compile(r"(했어|었어|았어|이야|거야|할까|볼까|하자|해봐|입력해|기록해|시작해|남겨|보여줘)$")
_BROKEN = re.compile(r"다요$|되요|기록죠|[은는] 하나요$|[두세네] 개요$")   # 모델이 사실 문장에 -요 만 붙인 비문
_TRIM = re.compile(r"[\s\"'“”‘’()\[\]*_`~.,!?…:;]+$")


@dataclass(frozen=True)
class Copy:
    title: str
    text: str
    tags: tuple


@dataclass(frozen=True)
class Generated:
    copy: Copy
    source: str                # llm | template
    attempts: int
    reason: str = ""           # 템플릿으로 바꾼 이유


# ---------------------------------------------------------------- 한국어 도우미

def has_final(word: str) -> bool:
    c = ord(word[-1]) - 0xAC00
    return 0 <= c < 11172 and c % 28 != 0


def fill(template: str, name: str) -> str:
    final = has_final(name)
    text = template.replace("{name}예요", f"{name}{'이에요' if final else '예요'}")
    return text.replace("{name}", name).replace("{obj}", "을" if final else "를")


_POLITE = (("하나다", "하나예요"), ("개다", "개예요"), ("가지다", "가지예요"), ("이다", "이에요"), ("있다", "있어요"), ("없다", "없어요"),
           ("된다", "돼요"), ("한다", "해요"), ("본다", "봐요"), ("온다", "와요"), ("쓴다", "써요"), ("남는다", "남아요"),
           ("었다", "었어요"), ("았다", "았어요"), ("했다", "했어요"))


def polite(fact: str) -> str:
    """사실 문장(-다)을 해요체로. 표에 없는 어미는 활용을 추측하지 않고 인용한다."""
    hit = next(((a, b) for a, b in _POLITE if fact.endswith(a)), None)
    return f"{fact[:-len(hit[0])]}{hit[1]}." if hit else f"'{fact}'라고 정리할 수 있어요."


# ---------------------------------------------------------------- 검사

def _sentences(text: str) -> list:
    """(문장, 마침표로 끝나는가). 마크다운 소제목은 뺀다."""
    lines = [re.sub(r"^[-*·•]\s+", "", l.strip()) for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]
    parts = [s for l in lines for s in re.split(r"(?<=[.!?…])\s+", l) if s]
    return [(_TRIM.sub("", s), bool(re.search(r"[.!?…][\"'”’)]*$", s))) for s in parts]


def tone_errors(text: str, *, strict: bool = True) -> list:
    def bad(s: str, ended: bool) -> bool:
        return bool(_FORMAL.search(s) or _PLAIN.search(s) or _BROKEN.search(s) or (strict and ended and not s.endswith(("요", "죠"))))
    return [f"해요체가 아님: '{s[-30:]}'" for s, ended in _sentences(text) if s and bad(s, ended)]


def name_errors(text: str, name: str) -> list:
    chars = [c for c in name if c.isalnum()]
    pattern = re.compile(r"[\s,.·\-]*".join(map(re.escape, chars)), re.I)
    wrong = sorted({m.group(0) for m in pattern.finditer(text)} - {name})
    return [f"앱 이름은 '{name}' 로만 쓴다: '{w}'" for w in wrong]


def known_text(facts: AppFacts) -> str:
    return " ".join((*facts.features, *facts.dev, facts.app["name"]))


def content_errors(text: str, facts: AppFacts) -> list:
    known = known_text(facts)
    body = text.replace(facts.app["name"], "")
    return [*(f"금지어 '{w}'" for w in BANNED if w in body),
            *(f"사실 목록에 없는 주장 '{w}'" for w in CLAIMS if w not in BANNED and w in body and w not in known),
            *(f"사실 목록에 없는 숫자 {n}" for n in sorted(numbers_in(body) - facts.numbers)),
            *name_errors(text, facts.app["name"]),
            *(["이모지를 쓰지 않는다"] if _EMOJI.search(text) else []),
            *(["한자나 일본어를 쓰지 않는다"] if _FOREIGN.search(text) else []),
            *(["주소나 계정(@)을 본문에 쓰지 않는다"] if re.search(r"https?://|www\.|@\w", text) else []),
            *(["< > 를 쓰지 않는다"] if re.search(r"[<>]", text) else [])]


def similar_to(text: str, others: Sequence[str]) -> bool:
    return any(difflib.SequenceMatcher(None, text, o, autojunk=False).ratio() >= SIMILAR for o in others)


def lint(c: Copy, p: Profile, facts: AppFacts, limit: int, others: Sequence[str] = ()) -> list:
    """위반 사유 목록. others = 다른 채널에 이미 쓴 본문."""
    lo, hi = p.chars[0], min(p.chars[1], limit)
    body = re.sub(r"(?m)^#{1,6}\s.*$", "", c.text)
    return [e for e in (
        len(c.text) > hi and f"본문 {len(c.text)}자. {hi}자 이하로 줄인다",
        len(c.text) < lo and f"본문 {len(c.text)}자. {lo}자 이상으로 쓴다",
        facts.app["name"] not in c.text and f"본문에 앱 이름 '{facts.app['name']}' 이 없음",
        p.title_max and not c.title and "title 이 비어 있음",
        p.title_max and len(c.title) > p.title_max and f"title {len(c.title)}자. {p.title_max}자 이하로 줄인다",
        p.layout == "markdown" and not re.search(r"(?m)^## ", c.text) and "마크다운 소제목(## )으로 나눈다",
        p.layout != "markdown" and re.search(r"(?m)^#{1,6}\s|\*\*", c.text) and "마크다운 기호를 쓰지 않는다",
        re.search(r"#[^\s#]", body) and "해시태그는 tags 에만 쓴다",
        len(c.tags) > p.tags and f"tags {len(c.tags)}개 > {p.tags}개",
        similar_to(c.text, others) and "다른 채널 문구와 너무 비슷함. 첫 문장과 구성을 바꾼다",
    ) if e] + tone_errors(c.text) + content_errors(c.text, facts) \
        + ([f"title: {e}" for e in tone_errors(c.title, strict=False) + content_errors(c.title, facts)] if c.title else [])


def clean_tags(raw: Sequence, p: Profile, facts: AppFacts) -> tuple:
    """형식에 맞고 금지어·근거 없는 주장이 없는 태그만 남기고, 모자라면 기본 태그로 채운다."""
    shape = re.compile(r"[a-z0-9]+" if p.ascii_tags else r"[0-9A-Za-z가-힣_]+")
    own = () if p.ascii_tags else (re.sub(r"[^0-9A-Za-z가-힣]", "", facts.app["name"]),)
    words = [re.sub(r"[\s#]", "", str(t)) for t in raw]
    words = [w.lower() for w in words] if p.ascii_tags else words
    good = [w for w in words if shape.fullmatch(w) and len(w) <= 20
            and not any(x in w for x in (*BANNED, *CLAIMS)) and not numbers_in(w)]
    return tuple(dict.fromkeys([*own, *good[:max(0, p.tags - len(own))], *p.base_tags]))[:p.tags]


# ---------------------------------------------------------------- 템플릿 (모델 없이, 사실만)

def _flow(facts: Sequence[str]) -> str:
    return "\n".join(facts)


def _article(intro: str, features: Sequence[str], dev: Sequence[str], closer: str, head: Callable[[str], str]) -> str:
    return "\n\n".join(p for p in (
        intro, head("담은 기능"), "\n\n".join(features), *((head("구현"), "\n\n".join(dev)) if dev else ()), head("마치며"), closer) if p)


LAYOUTS: Mapping[str, Callable] = {
    "lines": lambda i, f, d, c: "\n\n".join(x for x in (i, _flow(f), c) if x),
    "bullets": lambda i, f, d, c: "\n\n".join(x for x in (i, "\n".join(f"- {x}" for x in f), c) if x),
    "plain_article": lambda i, f, d, c: _article(i, f, d, c, lambda h: f"[{h}]"),
    "markdown": lambda i, f, d, c: _article(i, [f"- {x}" for x in f], [f"- {x}" for x in d], c, lambda h: f"## {h}"),
}


def template_copy(p: Profile, facts: AppFacts, turn: int, keep: int) -> Copy:
    """turn 만큼 사실 순서를 돌리고 keep 개만 쓴다. 같은 입력이면 같은 결과."""
    name, n = facts.app["name"], len(facts.features)
    order = [polite(facts.features[(turn + k) % n]) for k in range(min(keep, n))]
    dev = [polite(x) for x in facts.dev] if p.dev else []
    text = LAYOUTS[p.layout](fill(p.opener, name), order, dev, fill(p.closer, name))
    title = {True: f"{name} 개발기: 기능과 구현 정리", False: f"{name} - {order[0].rstrip('.')}"}[p.dev]
    return Copy((title if len(title) <= p.title_max else f"{name} 소개") if p.title_max else "", text, clean_tags((), p, facts))


def best_template(p: Profile, facts: AppFacts, turn: int, used: Sequence[str], check: Callable[[Copy], list]) -> Copy:
    """채널 검증을 통과하고 이미 쓴 본문과 다른 것 중 사실이 가장 많은 문구. 없으면 오류가 가장 적은 것."""
    n = len(facts.features)
    options = [template_copy(p, facts, turn + r, k) for k in range(n, 0, -1) for r in range(n)]

    def score(c: Copy) -> tuple:
        over = len(c.text) > p.chars[1]
        return len(check(c)), c.text in used, over
    return min(options, key=score)


# ---------------------------------------------------------------- 모델

def build_messages(label: str, p: Profile, facts: AppFacts, limit: int, errors: Sequence[str] = (), previous: str = "", turn: int = 0) -> list:
    """turn 만큼 사실 순서를 돌리고 채널별 첫 문장을 주어 채널마다 다른 글이 나오게 한다."""
    hi = min(p.chars[1], limit)
    name = facts.app["name"]
    rules = (
        f"text 는 {p.chars[0]}자 이상 {hi}자 이하다.",
        f"title 은 {p.title_max}자 이하로 쓴다." if p.title_max else "title 은 빈 문자열로 둔다.",
        f"tags 는 최대 {p.tags}개, # 없이 쓴다." + (" 영어 소문자와 숫자만 쓴다." if p.ascii_tags else "") if p.tags else "tags 는 빈 목록이다.",
        "모든 문장은 해요체(-요, -죠)로 끝낸다. -습니다, -다, 반말은 쓰지 않는다.",
        "사실 목록에 없는 기능, 숫자, 효과, 일화, 이용자 반응은 쓰지 않는다. 사실의 뜻을 넓히지 않는다.",
        "쓰지 않는 말: " + ", ".join(w for w in (*BANNED, *CLAIMS) if w not in known_text(facts)),
        f"앱 이름은 정확히 '{name}' 로 쓰고 한 번 이상 넣는다.",
        "이모지, 해시태그, 주소, 한자를 본문에 쓰지 않는다. 번호를 매긴 목록도 쓰지 않는다.",
        "마크다운 소제목 세 개로 나눈다. 소제목 줄은 '## 담은 기능', '## 구현', '## 마치며' 이고 줄바꿈은 \\n 으로 쓴다." if p.layout == "markdown" else "마크다운 기호 없이 일반 글로 쓴다.",
        '출력은 JSON 하나다: {"title":"...","text":"...","tags":["..."]}',
    )
    k = turn % len(facts.features)
    known = (*facts.features[k:], *facts.features[:k], *(facts.dev if p.dev else ()))
    user = [f"채널: {label}", f"글의 성격: {p.angle}", f"앱 이름: {name}",
            f"첫 문장: {fill(p.opener, name)}", *([f"끝 문장: {fill(p.closer, name)}"] if p.closer else []),
            "사실 목록 (이 순서로 쓴다):", *(f"- {polite(x)}" for x in known)]
    retry = ["이전 답:", previous, "이전 시도가 어긴 규칙이다. 모두 고쳐서 다시 쓴다:", *(f"- {e}" for e in errors)] if errors else []
    return [{"role": "system", "content": "당신은 앱을 직접 만든 사람의 글을 대신 쓰는 한국어 작가다.\n규칙:\n" + "\n".join(f"- {r}" for r in rules)},
            {"role": "user", "content": "\n".join([*user, *retry])}]


def parse_copy(raw: str, p: Profile, facts: AppFacts) -> Copy:
    """형식이 틀리면 ValueError."""
    d = extract_json(raw)
    if not isinstance(d.get("text"), str) or not isinstance(d.get("title", ""), str) or not isinstance(d.get("tags", []), list):
        raise ValueError("title, text 는 문자열, tags 는 목록이어야 함")
    return Copy(d.get("title", "").strip() if p.title_max else "", d["text"].strip(), clean_tags(d.get("tags", []), p, facts))


def generate(provider: Optional[Provider], label: str, p: Profile, facts: AppFacts, limit: int, *, fallback: Copy,
             others: Sequence[str] = (), check: Callable[[Copy], list] = lambda c: [], skip_reason: str = "", turn: int = 0) -> Generated:
    """검사를 통과한 모델 문구, 안 되면 fallback. 모델 예외는 호출자가 처리한다."""
    if provider is None:
        return Generated(fallback, "template", 0, skip_reason or "모델을 쓰지 않음")
    errors: list = []
    raw = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        raw = provider.generate(build_messages(label, p, facts, limit, errors, raw, turn), SCHEMA)
        try:
            c = parse_copy(raw, p, facts)
        except ValueError as e:
            errors = [f"JSON 형식 오류: {e}"]
            continue
        errors = lint(c, p, facts, limit, others) + check(c)
        if not errors:
            return Generated(c, "llm", attempt)
    return Generated(fallback, "template", MAX_ATTEMPTS, f"{MAX_ATTEMPTS}회 모두 검사 실패: " + "; ".join(errors[:5]))
