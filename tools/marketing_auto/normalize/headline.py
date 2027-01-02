"""캡션 모양 맞추기 (글꼴 읽기 외에는 순수 함수). 두 줄 제목과 제목 안 강조 1곳이 이 템플릿의 기본 모양이다.

제목의 줄바꿈과 강조는 이미 있으면 그대로 두고 없을 때만 채운다. 글자는 바꾸지 않는다.
"""
from __future__ import annotations

import re
from typing import Mapping, Sequence

import marketing_auto.bridge  # noqa: F401  (sys.path 설정)
from template.fonts import load_font, tokenize, wrap_tokens

HEAD_WEIGHT = 800
MIN_HEAD_PX = 56      # 제목 글자 크기 하한 (기본 72)
MIN_BREAK_CHARS = 7   # 이보다 짧은 제목은 한 줄로 둔다
_NAME = "{{app.name}}"
_MARK = re.compile(r"\[\[|\]\]")
_COUNT = re.compile(r"\d+\s?(?:분|초|단계)|(?:\d+|(?<![가-힣])(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열))\s?(?:개|번|가지|칸|장|마리|명|줄|등)"
                    r"|(?<![가-힣])(?:하나|둘|셋|넷)|\d+")
_TOKEN = re.compile(rf"\[\[.+?\]\]\S*|\{{\{{.+?\}}\}}\S*|(?:{_COUNT.pattern})\S*|\S+")   # 수량 표현은 줄 사이에서 끊지 않는다
# 강조에서 빼는 조사·어미 (긴 것부터)
_TAIL = re.compile(r"(?:이에요|예요|에서는|에서|에게|으로|까지|부터|마다|처럼|이랑|은|는|이|가|을|를|도|만|의|에|와|과|로)?[,.!?~]*$")
_VERB_END = re.compile(r"(?:요|죠|네|까|아|어|여|해|돼|러|게|고|지|는|할|한|된|봐|날|본|운)[.!?~]*$")
_JOIN = re.compile(r"(?:과|와|이랑)$")
_ADVERBS = ("자동으로", "직접", "따로", "한눈에", "바로")   # 조사까지 통째로 강조할 말
_WEAK = ("어떤", "어떻게", "언제", "어디", "다시", "나만", "혼자", "오늘", "모든")   # 강조해도 뜻이 서지 않는 말
MAX_PHRASE = 9        # 강조 구절의 글자 수 상한
MIN_BALANCE = 0.35    # 짧은 줄 / 긴 줄이 이보다 작으면 줄바꿈을 다시 고른다


def _plain(text: str) -> str:
    return _MARK.sub("", text)


def break_lines(headline: str, app_name: str) -> str:
    """한 줄이거나 두 줄 길이가 크게 다른 제목을, 어절 경계에서 길이가 가장 비슷한 두 줄로 나눈다."""
    def width(text: str) -> int:
        return len(_plain(text).replace(_NAME, app_name))

    def balance(lines: Sequence[str]) -> float:
        return min(map(width, lines)) / max(1, *map(width, lines))

    lines = headline.strip().split("\n")
    if len(lines) > 2 or (len(lines) == 2 and balance(lines) >= MIN_BALANCE):
        return headline
    words = _TOKEN.findall(headline)
    if len(words) < 2 or width(" ".join(words)) < MIN_BREAK_CHARS:
        return headline
    splits = [(" ".join(words[:k]), " ".join(words[k:])) for k in range(1, len(words))]
    best = max(splits, key=balance)
    return "\n".join(best) if len(lines) == 1 or balance(best) > balance(lines) else headline


def _stem(word: str) -> str:
    bare = word.rstrip(",.!?~")
    if bare in _ADVERBS:
        return bare
    core = _TAIL.sub("", word)
    return core if len(core) >= 2 else bare


def _is_bare(word: str) -> bool:
    """조사도 어미도 붙지 않아 뒷말과 한 덩어리로 읽히는 말 (예: '추가' 버튼)."""
    return (len(word) >= 2 and len(_TAIL.sub("", word)) in (1, len(word)) and word not in _WEAK
            and word not in _ADVERBS and not _VERB_END.search(word) and word[-1] not in "은는을를의,.!?~")


def _extend(text: str, start: int, core: str) -> tuple[int, str]:
    """[start, start+len(core)) 을 앞뒤로 이어진 명사까지 넓힌다: 'A와 B', '추가 버튼', '1등 기록', '별 하나'."""
    words = [(m.start(), m.group(0)) for m in re.finditer(r"(?<!\S)[^\s\x00]+", text)]
    k = next(i for i, (p, w) in enumerate(words) if p <= start < p + len(w))
    end = next(i for i, (p, w) in enumerate(words) if start + len(core) <= p + len(w))
    joined = lambda i, j: text[words[i][0]:words[j][0]] + _stem(words[j][1])  # noqa: E731
    same_line = lambda i, j: "\n" not in text[words[i][0]:words[j][0]]       # noqa: E731
    best = (start, core)
    tail = words[end][1]
    if (end + 1 < len(words) and same_line(end, end + 1) and (_JOIN.search(tail) or _is_bare(tail) or tail.endswith("등"))
            and not _VERB_END.search(words[end + 1][1]) and len(joined(k, end + 1)) <= MAX_PHRASE):
        end += 1
        best = (words[k][0], joined(k, end))
    if k > 0 and same_line(k - 1, k):
        prev = words[k - 1][1]
        if ((_JOIN.search(prev) and len(prev) > 2) or _is_bare(prev) or prev == "별") \
                and words[end][0] + len(best[1]) - words[k][0] + len(prev) <= words[end][0] + MAX_PHRASE - 1:
            best = (words[k - 1][0], text[words[k - 1][0]:best[0]] + best[1])
    return best


def _pick(text: str) -> tuple[int, str] | None:
    """한 줄에서 강조할 구절의 (위치, 글자): 부사 > 가장 긴 명사. 마땅한 말이 없으면 None."""
    spans = [(m.start(), m.group(0)) for m in re.finditer(r"(?<!\S)[^\s\x00]{2,}", text)]

    def usable(word: str) -> bool:
        core = _stem(word)
        return core in _ADVERBS or (len(_TAIL.sub("", word)) >= 2 or _is_bare(word)) and core not in _WEAK \
            and not _VERB_END.search(core) and not re.search(r"(?:요|죠|네|까)[.!?~]*$", word)

    nouns = [x for x in spans if usable(x[1])]
    if not nouns:
        return None
    pos, word = max(nouns, key=lambda x: (_stem(x[1]) in _ADVERBS, len(_stem(x[1])), -x[0]))
    return (pos, _stem(word)) if _stem(word) in _ADVERBS else _extend(text, pos, _stem(word))


def emphasize(headline: str, app_name: str = "") -> str:
    """강조가 없으면 한 곳을 고른다: 수량 표현 > 둘째 줄의 구절 > 첫 줄의 구절 > 마지막 어절. 앱 이름은 쪼개어 강조하지 않는다."""
    if "[[" in headline:
        return headline
    name = re.compile(r"\{\{.+?\}\}" + (f"|{re.escape(app_name)}" if app_name else ""))
    clean = name.sub(lambda m: "\x00" * len(m.group(0)), headline)
    start = clean.rfind("\n") + 1
    count, second = _COUNT.search(clean), _pick(clean[start:])
    last = re.search(r"(?<!\S)[^\s\x00]{2,}$", clean)
    hit = (_extend(clean, count.start(), count.group(0)) if count
           else (second[0] + start, second[1]) if second
           else _pick(clean[:start]) or ((last.start(), _stem(last.group(0))) if last else None))
    if hit is None:      # 앱 이름뿐인 제목은 이름 전체를 강조한다
        return name.sub(lambda m: f"[[{m.group(0)}]]", headline, count=1)
    pos, core = hit
    return f"{headline[:pos]}[[{core}]]{headline[pos + len(core):]}"


def _line_count(headline: str, app_name: str, width: int, px: int, family: str) -> int:
    return len(wrap_tokens(tokenize(headline.replace(_NAME, app_name)), load_font(family, HEAD_WEIGHT, px), width))


def fit_headline(headline: str, app_name: str, width: int, px: int, family: str) -> str:
    """정한 줄바꿈대로 그리면 세 줄 이상이 될 때만, 줄바꿈을 풀고 두 줄로 다시 나눈다."""
    if _line_count(headline, app_name, width, px, family) <= 2:
        return headline
    return break_lines(headline.replace("\n", " "), app_name)


def fit_size(headlines: Sequence[str], app_name: str, width: int, px: int, family: str) -> int:
    """모든 장의 제목이 두 줄 안에 드는 가장 큰 글자 크기. 장마다 크기가 달라지지 않게 한 벌에 하나만 쓴다."""
    return next((p for p in range(px, MIN_HEAD_PX, -2)
                 if all(_line_count(h, app_name, width, p, family) <= 2 for h in headlines)), MIN_HEAD_PX)


def settle_caption(preset: Mapping) -> dict:
    """제목이 한 줄인 장은 캡션을 한 줄만큼 내린다. 본문 위치와 카드까지의 간격이 모든 장에서 같아진다."""
    caption = next(l for l in preset["layers"] if l["type"] == "caption")
    head, canvas = preset["typography"]["headline"], preset["canvas"]
    line = int(head["size_px"]) * float(head["line_height"]) / canvas["height_px"] * 100
    width = round(canvas["width_px"] * (1 - 2 * caption["margin_x_pct"] / 100))

    def settle(slide: Mapping) -> dict:
        if _line_count(slide["headline"], "", width, int(head["size_px"]), preset["typography"]["families"]["headline"]) != 1:
            return dict(slide)
        layers = slide.get("layers") or {}
        return {**slide, "layers": {**layers, "caption": {**layers.get("caption", {}),
                                                         "margin_top_pct": caption["margin_top_pct"] + line}}}
    return {**preset, "slides": [settle(s) for s in preset["slides"]]}


def shape_slide(slide: Mapping, app_name: str, width: int = 930, px: int = 72,
                family: str = "system_sd_gothic") -> dict:
    """제목은 두 줄에 강조 1곳, 본문은 강조 없는 한 문단으로 맞춘 새 장."""
    body = re.sub(r"\s*\n\s*", " ", slide.get("body") or "")
    head = fit_headline(break_lines(slide["headline"], app_name), app_name, width, px, family)
    return {**slide, "headline": emphasize(head, app_name), "body": _plain(body)}
