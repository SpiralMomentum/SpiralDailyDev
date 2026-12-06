# marketing_auto Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 기존 `tools/marketing/` 렌더러를 읽기 전용으로 쓰는 별도 패키지 `tools/marketing_auto/` 를 만들어, 앱 하나의 이미지·영상 소재를 명령 하나로 만들고(카피만 교체 가능한 모델이 생성), 기존 구조 결과와 전후 비교 리포트를 낸다.

**Architecture:** 순수 함수 층(lint, 프롬프트, 경고 분류, 수정 규칙)과 부수효과 층(모델 호출, 측정·렌더, 파일)을 분리한다. 수정 루프는 `measure_slide` 로만 반복하고(렌더 없음) 확정 후 한 번 렌더한다. 카피 수정은 조합별 사본, 프로필은 새 화면 이름 추가만 한다.

**Tech Stack:** Python 3 표준 라이브러리 + 기존 의존성(PyYAML, Pillow, imageio-ffmpeg). 테스트는 기존과 같이 `unittest`. 모델은 Ollama HTTP(`urllib`), 임의 CLI(`subprocess`), 고정 파일.

**Spec:** `docs/superpowers/specs/2026-12-07-marketing-auto-design.md`

## Global Constraints

- `tools/marketing/` 아래 파일은 한 줄도 바꾸지 않는다. 필요한 것은 import 한다: `template.render.{measure_slide, render_to_files}`, `template.video.{render_video, Motion}`, `template.checks.{content_bbox_crop, suggest_crop}`, `variations.{STYLES, style_preset, load_app, shots_of, default_copy, MARKETING_DIR}`, `video.vertical`, `audit.kind` (경고 분류기, 이미 존재), `common.envfile.{parse_env, merge_sources}`.
- 새 코드는 `tools/marketing_auto/` 에만. 작업 산출물은 `tools/marketing_auto/work/`, `tools/marketing_auto/out/` (둘 다 gitignore).
- CLI 출력: stdout JSON 한 줄, 로그 stderr. 종료 코드 `run`: 0 경고 없음, 1 경고 남음(산출물 있음), 2 입력 오류.
- 카피 lint 값: 장 수 4, 제목 2줄 이하, 한 줄 18자 이하(`[[ ]]` 표시 제외, `{{app.name}}` 은 프로필 name 으로 치환해 셈), 강조 `[[ ]]` 장당 0~1개, 화면 나란히 최대 2, `with` 포함 합계 최대 3.
- 생성 재시도 최대 3회, 수정 루프 조합당 최대 4회, 크롭 높이 탐색 단위 0.01, 노출 높이 하한은 프리셋 `layout.visual_min_height_pct` 값(현재 60).
- 생성 말투 = 기존 카피 파일의 말투에서 `legacy_` 로 시작하는 것 제외. 조합 = 카피 파일 `combos`, 없으면 (말투 정렬 x `STYLES` 정렬). 영상 = 조합 앞 2개, `video.vertical` 로 9:16.
- 새 크롭 이름: `<원래이름>__r2`, `<원래이름>__r3`.
- 모델 기본값: `MKT_AUTO_LLM=ollama`, `MKT_AUTO_OLLAMA_HOST=http://localhost:11434`, temperature 0, seed 42. 모델 이름 기본값은 Task 10 에서 정한다.
- 함수형 스타일: 순수 함수와 부수효과 분리, 불변 데이터(dict 를 고치지 말고 새로 만든다).

## Review Focus

- 모델이 JSON 이 아닌 응답(코드펜스, 앞뒤 설명문)을 낼 때 -> JSON 부분을 추출하고, 추출 실패는 lint 실패와 같이 재시도 사유가 된다. (Task 4 `test_extract_json_*`)
- 모델이 없는 화면 이름이나 장 수 3/5 를 낼 때 -> 렌더 전에 lint 가 막고 재시도, 3회 실패면 그 말투만 빠지고 run 은 계속. (Task 5 `test_voice_dropped_after_three_failures`)
- Ollama 서버가 꺼져 있을 때 -> 첫 호출에서 연결 오류를 잡아 종료 코드 2 와 "ollama serve 실행 필요" 메시지. 스택트레이스로 끝나지 않는다. (Task 8 `test_run_exit2_when_provider_unreachable`)
- 같은 입력으로 두 번 run -> 캐시로 같은 카피, 같은 fixes, 같은 지표. (Task 8 `test_run_is_deterministic`)
- 수정이 다른 조합으로 번지는 경우 -> 한 조합 수정 후 같은 말투를 쓰는 다른 조합의 카피·지표가 바뀌지 않는다. (Task 7 `test_fix_does_not_leak_to_other_combo`)

---

### Task 1: 패키지 골격, 설정, 기존 코드 연결

**Files:**
- Create: `tools/marketing_auto/__init__.py`, `tools/marketing_auto/__main__.py`(빈 서브커맨드 골격), `tools/marketing_auto/bridge.py`, `tools/marketing_auto/config.py`, `tools/marketing_auto/.gitignore`, `tools/marketing_auto/README.md`(사용법 초안), `tools/marketing_auto/tests/__init__.py`, `tools/marketing_auto/tests/test_config.py`

**Interfaces:**
- Produces:
  - `bridge.py`: import 시 `tools/marketing` 을 `sys.path` 맨 앞에 넣고 Global Constraints 의 기존 심볼을 다시 내보낸다. 상수 `AUTO_DIR: Path`, `WORK_DIR = AUTO_DIR / "work"`, `OUT_DIR = AUTO_DIR / "out"`.
  - `config.py`: `@dataclass(frozen=True) class Config: llm: str; model: str; ollama_host: str; llm_cmd: str; seed: int`, `load_config(env: Mapping[str,str] | None = None, env_file: Path = AUTO_DIR / ".env") -> Config` (기본값 < .env < 환경변수, `common.envfile.merge_sources` 사용).
- import 규약: 패키지 이름은 `marketing_auto`, top-level 은 `tools/`. 테스트는 `cd tools && python3 -m unittest ...` 로 돌리고 `from marketing_auto.x import y` 로 import 한다. 각 테스트 모듈은 `import marketing_auto.bridge` 를 먼저 해 기존 렌더러 경로를 맞춘다.
- `__main__.py` 는 `python3 tools/marketing_auto <cmd>` 로 실행되므로 첫 줄에서 `AUTO_DIR.parent`(`tools/`)를 `sys.path` 에 넣은 뒤 `from marketing_auto...` 로 import 한다 (상대 import 금지).

- [ ] **Step 1: 실패하는 테스트**

```python
def test_defaults(self):
    c = load_config(env={}, env_file=Path("/nonexistent"))
    self.assertEqual((c.llm, c.ollama_host, c.seed), ("ollama", "http://localhost:11434", 42))

def test_env_overrides_file(self):  # tmp .env 에 MKT_AUTO_LLM=fixture, env 에 MKT_AUTO_LLM=command
    self.assertEqual(load_config(env={"MKT_AUTO_LLM": "command"}, env_file=tmp).llm, "command")

def test_bridge_exports_existing_symbols(self):
    from marketing_auto import bridge
    self.assertIn("screen_crop", bridge.STYLES)
    self.assertEqual(bridge.kind("화면 노출 높이 40% < 하한 60%"), "visible_height")
```

- [ ] **Step 2: 실행해 실패 확인** — `cd tools && python3 -m unittest marketing_auto.tests.test_config -v` → ImportError
- [ ] **Step 3: 구현** (`.gitignore`: `work/`, `out/`, `.env`)
- [ ] **Step 4: 통과 확인** — 같은 명령 → OK
- [ ] **Step 5: 기존 테스트 무변경 확인** — `cd tools/marketing && python3 -m unittest discover -s tests` → 기존과 같은 결과, `git status tools/marketing` 변경 없음
- [ ] **Step 6: Commit** — `feat(marketing_auto): 패키지 골격과 설정, 기존 렌더러 연결`

이후 모든 테스트 명령은 `cd tools && python3 -m unittest marketing_auto.tests.<모듈> -v` 형식이다.

---

### Task 2: 카피 lint

**Files:**
- Create: `tools/marketing_auto/copygen/__init__.py`, `tools/marketing_auto/copygen/lint.py`, `tools/marketing_auto/tests/test_lint.py`

**Interfaces:**
- Produces: `lint_slides(slides: Sequence[Mapping], *, screens: Mapping[str, Mapping], facts_numbers: frozenset[int], app_name: str, register: str) -> list[str]` — 위반 사유 문자열 목록(빈 목록이면 통과). 사유는 `"slide[1].headline: 한 줄 19자 > 18자"` 처럼 장 번호·필드·값을 담는다(재시도 프롬프트에 그대로 들어간다).
- Produces: `numbers_in(text: str) -> frozenset[int]`.

규칙(정확한 값):
- 금지어(부분 일치): `최고, 1위, 가장, 최초, 유일, 완벽, 혁신, 압도, 더 빠른, 더 쉬운, 더 편한, 사용자들, 후기, 리뷰, 만족도, 별점, 다운로드`
- `register == "honorific"`: headline·body 각 줄에서 `[[ ]]`·문장부호·공백을 뗀 끝이 `다`, `니까`, `냐` 로 끝나면 위반 (합쇼체·평서 반말 차단, 명사 종결 허용).
- 숫자: 아라비아 `\d+`, 단독 `하나|둘|셋|넷|다섯|여섯|일곱|여덟|아홉|열`, 관형 `(한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s?(개|번|가지|칸|장|마리|명|줄|등)` 를 정수로. `facts_numbers` 에 없으면 위반.

- [ ] **Step 1: 실패하는 테스트** (각각 한 가지 위반만 넣은 4장 카피 fixture `ok_slides()` 에서 변형)

```python
def test_ok(self): self.assertEqual(lint(ok_slides()), [])
def test_slide_count(self): self.assertTrue(any("장 수" in e for e in lint(ok_slides()[:3])))
def test_three_headline_lines(self): ...  # "a\nb\nc" -> "줄 수"
def test_line_19_chars(self): ...         # "가"*19 -> "19자 > 18자"; "[[가]]"+"가"*17 통과
def test_two_emphasis(self): ...          # "[[a]] [[b]]" -> "강조"
def test_unknown_screen(self): ...        # screen "nope" -> "화면"
def test_three_side_by_side(self): ...    # screen [a,b], with [c,d] -> "합계"
def test_banned_word(self): ...           # "가장 쉬운 메모" -> "금지어"
def test_hapsyo_ending(self): ...         # "바로 시작합니다" -> "말투"; "그게 전부예요", "미, 메모" 통과
def test_number_not_in_facts(self): ...   # facts {2}: "버튼은 3개예요" 위반, "칸은 두 개예요" 통과, "한 마리" -> 1 위반
def test_numbers_in(self): self.assertEqual(numbers_in("카드 한 장에 [[2개]], 하나만"), {1, 2})
```

- [ ] **Step 2: 실패 확인** — ImportError
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: Commit** — `feat(marketing_auto): 카피 lint`

---

### Task 3: 입력 — 사실 목록, 말투, 조합

**Files:**
- Create: `tools/marketing_auto/facts/daily_memo.yaml`, `facts/luck_insight.yaml`, `facts/world_of_beast.yaml`, `tools/marketing_auto/voices.yaml`, `tools/marketing_auto/inputs.py`, `tools/marketing_auto/tests/test_inputs.py`

**Interfaces:**
- Consumes: `bridge.load_app`, `bridge.STYLES`, `bridge.default_copy`, Task 2 `lint_slides`
- Produces:
  - `@dataclass(frozen=True) class Fact: text: str; screen: str; numbers: tuple[int, ...]`
  - `load_facts(app_id: str) -> tuple[Fact, ...]` (screen 이 프로필에 없으면 ValueError)
  - `facts_numbers(facts) -> frozenset[int]`
  - `load_voice_defs() -> dict[str, str]` (이름 -> 설명. mutter, maker, question, facts)
  - `existing_voices(app: Mapping) -> dict[str, list[dict]]` — 기존 카피의 voices 중 `legacy_` 제외
  - `combos_for(app: Mapping, voice_names: Iterable[str]) -> list[tuple[str, str]]` — 카피 파일 `combos` 중 voice_names 에 있는 것, 없으면 `sorted(voice_names) x sorted(STYLES)`
  - `video_combos(combos) -> list[tuple[str, str]]` = 앞 2개

facts 파일 형식: `- {text: "...", screen: <프로필 화면 이름>, numbers: [..]}`. 내용은 각 `tools/marketing/copy/<app>.yaml` 머리 주석과 그 카피가 쓰는 숫자(예: daily_memo 입력 칸 2, 추가 버튼 1, 자동 기록 2. world_of_beast 카드당 1마리, 별 1개, 목록/지도 2가지. luck_insight 물음표 4개, 한 줄 문구 1, 1등 1)에서 옮긴다. 주석에 없는 사실은 넣지 않는다.

voices.yaml 설명(정확한 문구): mutter "혼잣말 메모체. 써 본 사람이 혼자 적는 듯한 짧은 문장", maker "만든 사람의 일기체. 만든 이유와 의도를 담담히", question "질문형. 첫 장은 독자에게 묻고 뒤에서 답한다", facts "사실 나열. 숫자와 기능 이름 위주로 짧게".

- [ ] **Step 1: 실패하는 테스트**

```python
def test_combos_daily_memo(self): self.assertEqual(len(combos_for(app("daily_memo"), existing_voices(app("daily_memo")))), 23)
def test_combos_fallback(self): self.assertEqual(len(combos_for(app("luck_insight"), ["mutter", "facts"])), 32)
def test_legacy_excluded(self): self.assertNotIn("legacy_ig_carousel", existing_voices(app("daily_memo")))
def test_facts_screens_exist(self): ...    # 3개 앱 모두 load_facts 성공
def test_existing_copy_passes_lint(self):  # 3개 앱 x legacy 제외 말투 모두 lint_slides == []
    ...
```

`test_existing_copy_passes_lint` 가 실패하면 facts 의 numbers 를 기존 카피 주석 근거로 보강하거나 lint 규칙 정규식을 고친다. 주석 근거 없는 숫자를 facts 에 넣어 통과시키지 않는다. 근거가 없어 통과할 수 없는 문장이 있으면 그 문장과 사유를 테스트의 `KNOWN_EXISTING_VIOLATIONS` 상수에 적고 보고한다(스펙 8절: 기존 쪽 렌더는 막지 않음).

- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현과 데이터 작성**
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: Commit** — `feat(marketing_auto): 사실 목록, 말투 정의, 조합 규칙`

---

### Task 4: 모델 백엔드

**Files:**
- Create: `tools/marketing_auto/llm/__init__.py`, `llm/base.py`, `llm/fixture.py`, `llm/command.py`, `llm/ollama.py`, `llm/cache.py`, `tools/marketing_auto/tests/test_llm.py`

**Interfaces:**
- Produces:
  - `base.py`: `class Provider(Protocol): name: str; model: str; def generate(self, messages: list[dict], schema: dict) -> str`. `class ProviderUnavailable(Exception)`. `extract_json(text: str) -> dict` (코드펜스 제거 후 첫 `{` 부터 짝 맞는 `}` 까지, 실패 시 `ValueError`).
  - `FixtureProvider(responses: Sequence[str])` — 호출 순서대로 돌려줌, 소진 시 마지막 반복. name="fixture".
  - `CommandProvider(cmd: str, timeout: int = 300)` — `shlex.split(cmd)`, 프롬프트(메시지들을 `"[role]\ncontent"` 로 이어 붙이고 끝에 스키마 JSON) stdin, stdout 반환. 실행 파일 없음 -> `ProviderUnavailable`. model = cmd.
  - `OllamaProvider(host: str, model: str, seed: int)` — POST `{host}/api/chat` body `{"model","messages","format": schema,"stream": false,"options":{"temperature":0,"seed":seed}}`, 반환 `["message"]["content"]`. 연결 실패 -> `ProviderUnavailable("ollama serve 실행 필요: <host>")`.
  - `CachedProvider(inner: Provider, cache_dir: Path)` — 키 `sha256(json.dumps([inner.name, inner.model, messages, schema], ensure_ascii=False, sort_keys=True))`, 파일 `<cache_dir>/<key>.json`. fixture 는 캐시하지 않는다.
  - `make_provider(cfg: Config, cache_dir: Path) -> Provider`

- [ ] **Step 1: 실패하는 테스트**

```python
def test_extract_json_fenced(self): self.assertEqual(extract_json('설명\n```json\n{"a": {"b": 1}}\n```'), {"a": {"b": 1}})
def test_extract_json_garbage(self): self.assertRaises(ValueError, extract_json, "no json")
def test_command_echo(self): self.assertIn("hello", CommandProvider("cat").generate([{"role":"user","content":"hello"}], {}))
def test_command_missing_binary(self): self.assertRaises(ProviderUnavailable, CommandProvider("nope-xyz").generate, [], {})
def test_ollama_request_shape(self):   # http.server 스레드로 가짜 서버, 받은 body 의 options.temperature==0, seed, format==schema 확인
def test_ollama_unreachable(self): self.assertRaises(ProviderUnavailable, OllamaProvider("http://127.0.0.1:9", "m", 42).generate, [], {})
def test_cache_hits_once(self):        # 호출 수를 세는 가짜 provider, 같은 입력 2회 -> inner 1회
```

- [ ] **Step 2: 실패 확인** · **Step 3: 구현** · **Step 4: 통과 확인**
- [ ] **Step 5: Commit** — `feat(marketing_auto): 교체 가능한 모델 백엔드(ollama, command, fixture)와 응답 캐시`

---

### Task 5: 카피 생성 (프롬프트, 재시도)

**Files:**
- Create: `tools/marketing_auto/copygen/prompt.py`, `copygen/generate.py`, `tools/marketing_auto/tests/test_generate.py`

**Interfaces:**
- Consumes: Task 2 `lint_slides`, Task 3 `Fact`, `facts_numbers`, `load_voice_defs`, Task 4 `Provider`, `extract_json`
- Produces:
  - `SCHEMA: dict` — `{"type":"object","properties":{"slides":{"type":"array","minItems":4,"maxItems":4,"items":{"type":"object","properties":{"headline":{"type":"string"},"body":{"type":"string"},"screen":{"anyOf":[{"type":"string"},{"type":"array","items":{"type":"string"}}]},"with":{"type":"array","items":{"type":"string"}}},"required":["headline","body","screen"]}}},"required":["slides"]}`
  - `build_messages(app: Mapping, voice: str, voice_desc: str, facts: Sequence[Fact], errors: Sequence[str] = ()) -> list[dict]` — system: 역할과 규칙(Global Constraints lint 값, 금지어, 해요체, 사실 목록 밖 내용 금지, 줄바꿈 `\n`, 강조 `[[ ]]`, 앱 이름 `{{app.name}}` 허용). user: 앱 이름, 말투 이름·설명, 사실 목록(텍스트+화면), 쓸 수 있는 화면 이름 목록(프로필 screens 키, `__r` 포함 이름 제외), 이전 시도의 lint 사유(errors 가 있을 때만). 기존 카피 문장은 넣지 않는다.
  - `@dataclass(frozen=True) class VoiceResult: voice: str; slides: tuple[dict, ...] | None; attempts: int; errors: tuple[str, ...]`
  - `generate_voice(provider, app, voice, voice_desc, facts, *, max_attempts=3) -> VoiceResult` — 응답 -> `extract_json` -> `lint_slides`. 실패 사유(JSON 오류 포함)를 다음 시도 errors 로. 3회 실패 시 slides=None.
  - `generate_copy(provider, app, voices: Mapping[str,str], facts) -> dict[str, VoiceResult]`

- [ ] **Step 1: 실패하는 테스트** (FixtureProvider 사용)

```python
def test_first_try_ok(self): r = gen([GOOD]); self.assertEqual((r.attempts, r.slides is not None), (1, True))
def test_retry_carries_errors(self):  # [BAD_19CHARS, GOOD] -> attempts 2, 두 번째 messages 에 "19자" 포함 (기록하는 가짜 provider)
def test_voice_dropped_after_three_failures(self): r = gen(["not json", BAD, BAD]); self.assertIsNone(r.slides); self.assertEqual(r.attempts, 3)
def test_prompt_has_no_existing_copy(self):  # build_messages 출력에 기존 daily_memo 카피 문장 "장보기 목록 적다가" 없음
def test_prompt_lists_facts_and_screens(self): ...
```

- [ ] **Step 2~4** 실패 확인 · 구현 · 통과 확인
- [ ] **Step 5: Commit** — `feat(marketing_auto): lint 통과까지 재시도하는 카피 생성`

---

### Task 6: 수정 규칙 (순수)

**Files:**
- Create: `tools/marketing_auto/autofix/__init__.py`, `autofix/crop.py`, `autofix/rules.py`, `tools/marketing_auto/tests/test_rules.py`

**Interfaces:**
- Consumes: `bridge.content_bbox_crop`, `bridge.suggest_crop`, `bridge.kind`
- Produces:
  - `crop.py`: `suggest_for(img: PIL.Image.Image, crop: Sequence[float] | None) -> list[float]` — `template/__main__.py:39-49` 분기 그대로(높이 `round(y1-y0,2) >= 1.0` 이면 `content_bbox_crop(img)`, 아니면 `suggest_crop(img, round(y1-y0,2), current_y0=y0)`).
  - `rules.py`:
    - `@dataclass(frozen=True) class Fix: rule: str; step: int; slide: int; profile_add: Mapping[str, dict]; slide_patch: Mapping[str, Any]` (profile_add: 새 화면 이름 -> 항목, slide_patch: 그 장 카피에 덮어쓸 키)
    - `@dataclass(frozen=True) class Escalate: rule: str; slide: int; warning: str; reason: str`
    - `candidates(kind: str, slide_index: int, slide: Mapping, screens: Mapping[str, dict], shots: Sequence[Path], empty_band: Callable[[str], float]) -> list[Fix | Escalate]` — 경고 종류별로 스펙 5.6 표의 단계를 순서대로 담은 목록. 마지막 원소는 항상 `Escalate`. 대상 화면 = 그 장 `screen` 의 마지막 이름.
      - `empty_band` (R2): 1) `<name>__r2` = `suggest_for` 결과 크롭 2) 같은 shot 의 다른 이름들을 `empty_band(name)` 오름차순, 같으면 등록 순서로 하나씩 `screen` 교체
      - `visible_height` (R3): 1) 같은 shot 에서 크롭 높이가 현재보다 큰 이름을 높이 오름차순(같으면 등록 순)으로 하나씩 2) `<name>__r3` 높이 h 후보를 현재 높이+0.01 부터 1.0 까지 0.01 단위로 `Fix` 여러 개(위치는 `suggest_for` 로 높이 h 의 창) — 루프가 처음 통과하는 h 를 고른다
      - `scale` (R4): 1) `screen` 이 목록이면 앞 1개로
      - `caption_overflow` (R6): `Fix(rule="R6", slide_patch={"__regen__": True})` (루프가 재생성 처리)
      - `contrast`, `visible_width`, 그 외: 즉시 `Escalate`
    - `same_shot_names(screens, name) -> list[str]` (등록 순서, 자신과 `__r` 이름 제외)

- [ ] **Step 1: 실패하는 테스트** (daily_memo 실제 프로필·스크린샷 사용)

```python
def test_suggest_matches_cli(self):  # list_top, form 두 화면: suggest_for == `python3 -m template suggest-crop` stdout 의 suggested
def test_r2_order(self):   # kind empty_band, screen "form" -> [Fix(R2,1,profile_add={"form__r2":...}), Fix(R2,2,screen=...)..., Escalate]
def test_r3_taller_first(self):  # screen "list_top"(0.62) -> 첫 Fix 는 shot 0 중 높이 > 0.62 인 최소 높이 이름 "extra3"(0.78)
def test_r4_multi_to_one(self): # screen ["form_full","saved"] -> slide_patch {"screen": "form_full"}
def test_r5_escalates(self): self.assertIsInstance(candidates("visible_width", ...)[0], Escalate)
def test_rules_are_pure(self):  # 입력 dict 를 deepcopy 와 비교해 변경 없음
```

- [ ] **Step 2~4** 실패 확인 · 구현 · 통과 확인
- [ ] **Step 5: Commit** — `feat(marketing_auto): 운영 규칙 4절 수정 규칙을 순수 함수로`

---

### Task 7: 수정 루프

**Files:**
- Create: `tools/marketing_auto/autofix/loop.py`, `tools/marketing_auto/tests/test_loop.py`

**Interfaces:**
- Consumes: Task 6 `candidates`, `Fix`, `Escalate`; `bridge.measure_slide`, `bridge.style_preset`, `bridge.STYLES`, `bridge.vertical`
- Produces:
  - `@dataclass(frozen=True) class ComboKey: voice: str; style: str; aspect: str` (`"1:1"` | `"9:16"`), `.id` = `f"{voice}_{style}_{aspect.replace(':','x')}"`
  - `@dataclass(frozen=True) class ComboResult: key: ComboKey; slides: tuple[dict, ...]; profile_add: Mapping[str, dict]; fixes: tuple[dict, ...]; escalations: tuple[Escalate, ...]; metrics: tuple[dict, ...]; warnings: tuple[tuple[str, ...], ...]; regen_requested: bool`
  - `build_preset(key, slides, profile) -> dict` — `style_preset(key.id, slides, profile, STYLES[key.style])`, 9:16 이면 `vertical(...)`
  - `measure_all(preset, shots) -> list[dict]` — 장별 `measure_slide`
  - `fix_combo(key, slides, profile, shots, *, max_rounds=4) -> ComboResult`

알고리즘(`fix_combo`):
```
state = (slides, profile_add={})
round = 0
while round < max_rounds and 경고 있는 장이 있음:
    round += 1
    첫 번째 경고 장 i, 그 장의 첫 경고 w (kind(w))
    for step in candidates(kind, i, ...):
        Escalate -> escalations 에 추가, 이 (i, kind) 는 이후 건너뜀, break
        Fix(R6) -> regen_requested=True, escalations 에 R6 기록 대신 루프 종료 (재생성은 run 이 처리)
        후보 상태 적용 -> 재측정
        채택 조건: 장 i 의 경고 수가 줄고, 어떤 장에도 이전에 없던 경고 kind 가 생기지 않음
        채택 -> fixes 에 {round, slide, rule, step, warning, before, after} 기록, break
        아니면 취소 (다음 후보)
```
프로필은 `{**profile, "screens": {**profile["screens"], **profile_add}}` 로만 만든다. 입력은 바꾸지 않는다.

- [ ] **Step 1: 실패하는 테스트** (daily_memo 실제 데이터)

```python
def test_no_warning_no_change(self):  # 경고 없는 조합 -> fixes == (), slides 그대로
def test_visible_height_fixed_or_escalated(self):  # 노출 높이 경고가 나는 실제 조합(audit 로 찾아 상수로 고정) -> 경고 감소 또는 Escalate 기록
def test_fix_does_not_leak_to_other_combo(self):  # 같은 말투 두 스타일: 한 조합 fix_combo 후 다른 조합 build_preset+measure_all 결과가 원래와 동일
def test_rollback_when_new_warning(self):  # 가짜 candidates(monkeypatch)로 새 경고를 만드는 Fix 를 주면 채택되지 않음
def test_idempotent(self):  # 결과 slides/profile_add 로 다시 fix_combo -> fixes == ()
```

- [ ] **Step 2~4** 실패 확인 · 구현 · 통과 확인
- [ ] **Step 5: Commit** — `feat(marketing_auto): 측정 기반 자동 수정 루프`

---

### Task 8: run 파이프라인과 CLI

**Files:**
- Create: `tools/marketing_auto/pipeline.py`, `tools/marketing_auto/tests/test_pipeline.py`
- Modify: `tools/marketing_auto/__main__.py`

**Interfaces:**
- Consumes: Task 1~7 전부, `bridge.render_to_files`, `bridge.render_video`, `bridge.Motion`, `bridge.shots_of`, `bridge.MARKETING_DIR`
- Produces:
  - `run(app_id: str, provider: Provider, out_dir: Path, work_dir: Path) -> dict` — 반환 = `run.json` 내용: `{app, provider, model, voices: {v: {attempts, ok, errors}}, combos: [{id, aspect, files, fixes, escalations, warnings_initial, metrics_initial, warnings, metrics}]` (`*_initial` = 수정 전 `measure_all` 결과, Task 9 비교용)`, videos: [path], llm_calls, regenerations, fixes_applied, escalated, seconds, ok}`
  - 순서: 카피 생성(`existing_voices` 의 이름만, 설명은 `load_voice_defs`) -> `work/<app>/copy.yaml` 기록 -> 조합 = `combos_for(app, 생성 성공한 말투)` + 9:16 = `video_combos` 각각 `fix_combo` -> R6 요청이면 그 말투를 넘친 장 정보(errors 에 `"slide[i] 캡션 영역 초과, 더 짧게"`)와 함께 1회 재생성 후 그 조합만 다시 `fix_combo` -> 1:1 은 `render_to_files(out/<app>/after/)`, 9:16 은 `render_video(out/<app>/after/<id>.mp4)` -> `work/<app>/fixes.jsonl`, `out/<app>/after/run.json`
  - CLI: `python3 tools/marketing_auto run --app <id> [--llm fixture|command|ollama] [--model M] [--fixture FILE]`, `python3 tools/marketing_auto copy --app <id>` (카피만 생성해 stdout). 종료 코드 Global Constraints 대로. `ProviderUnavailable` -> 코드 2, stdout `{"ok": false, "error": "..."}`.
  - `--llm fixture --fixture FILE`: FILE 은 `{voice: [4장]}` yaml. 테스트와 "기존 카피를 그대로 넣었을 때" 비교용.

- [ ] **Step 1: 실패하는 테스트** (luck_insight, fixture = 기존 카피의 voices 를 그대로 응답하는 provider, tmp out/work)

```python
def test_run_writes_outputs(self):  # run.json 존재, combos 32 + 9:16 2, after/ 에 jpg 32*4, mp4 2
def test_run_is_deterministic(self):  # 두 번 run -> run.json 에서 seconds 뺀 내용 동일
def test_run_exit2_when_provider_unreachable(self):  # CLI subprocess, --llm ollama, MKT_AUTO_OLLAMA_HOST=http://127.0.0.1:9 -> returncode 2, stdout JSON ok false
def test_existing_files_untouched(self):  # run 전후 tools/marketing/apps, copy 의 파일 sha256 동일
```

- [ ] **Step 2~4** 실패 확인 · 구현 · 통과 확인 (렌더가 있어 느리면 test 클래스에 `setUpClass` 로 1회만 run)
- [ ] **Step 5: Commit** — `feat(marketing_auto): run 파이프라인과 CLI`

---

### Task 9: 전후 비교

**Files:**
- Create: `tools/marketing_auto/compare/__init__.py`, `compare/baseline.py`, `compare/report.py`, `tools/marketing_auto/tests/test_compare.py`
- Modify: `tools/marketing_auto/__main__.py` (`compare` 서브커맨드)

**Interfaces:**
- Consumes: `bridge.*`, Task 3 `existing_voices`, `combos_for`, `video_combos`, Task 7 `ComboKey`, `build_preset`, `measure_all`, Task 2 `lint_slides`, Task 8 `run`
- Produces:
  - `baseline.render_before(app_id, out_dir) -> dict` — 기존 프로필·기존 카피(legacy 제외)·같은 조합으로 `render_to_files` + 앞 2개 9:16 `render_video` + 측정. 반환 형식은 `run.json` 의 combos 와 같은 키(fixes, escalations 는 빈 값), 추가로 `seconds`. 파일 이름은 after 와 같은 `ComboKey.id` 규칙(`v01_` 접두 없음).
  - `report.build(before: dict, after: dict, app: Mapping, facts) -> dict` (순수) — 조합별 `{id, warnings_before, warnings_after, metrics_before, metrics_after}` (지표: `visible_height_pct`, `empty_band_pct`, `min_screen_scale`, 대비 최저값), 말투별 장별 `{headline/body before, after, lint_before, lint_after}`, 합계(경고 수 전/후, 경고 종류별 `kind` 집계), 실행 정보(after 의 provider, model, llm_calls, regenerations, fixes_applied, escalated, seconds 와 before 의 seconds), `limits: "사실 여부는 숫자·금지어만 자동 검사함"`
  - `report.write_html(report: dict, before_dir: Path, after_dir: Path, path: Path) -> Path` — 표 + 조합·장별 `<img>` 전|후 나란히(상대 경로), 영상은 `<video>`.
  - CLI: `python3 tools/marketing_auto compare --app <id> [run 과 같은 모델 옵션] [--reuse-after]` -> `out/<app>/report/index.html`, `report.json`. stdout `{"ok": true, "report": path, "warnings_before": n, "warnings_after": m}`.

- [ ] **Step 1: 실패하는 테스트**

```python
def test_build_counts(self):  # 손으로 만든 before/after dict -> 합계와 kind 집계 정확
def test_build_is_pure(self): ...
def test_same_combo_ids(self):  # luck_insight: render_before 의 id 집합 == run(fixture=기존카피) 의 id 집합
def test_fixture_with_existing_copy_equals_before(self):  # fixture 로 기존 카피를 그대로 넣은 run 의 수정 전 지표 == before 지표 (렌더러 공유 확인)
def test_html_written(self): ...  # index.html 에 조합 수만큼 행, img src 파일 존재
```

- [ ] **Step 2~4** 실패 확인 · 구현 · 통과 확인
- [ ] **Step 5: Commit** — `feat(marketing_auto): 기존 구조 대비 전후 비교 리포트`

---

### Task 10: 로컬 모델 설치·선정과 실제 비교 실행

설치와 내려받기는 사용자 기기에 수 GB 를 쓰므로 이 Task 시작 전에 사용자에게 진행 여부를 한 번 확인한다.

**Files:**
- Modify: `tools/marketing_auto/config.py` (모델 기본값), `tools/marketing_auto/README.md` (설치·사용법·선정 결과)
- Create: `docs/superpowers/specs/2026-12-07-marketing-auto-model-selection.md`

- [ ] **Step 1:** `brew install ollama`, `ollama serve` (백그라운드), 후보 2~3개 `ollama pull`.
- [ ] **Step 2: 후보 라이선스 확인** — 각 후보의 라이선스 원문 URL 을 열어 상업 이용 가능 조항을 인용으로 기록한다. 원문 확인이 안 된 후보는 제외한다 (프로젝트 메모리: 리서치 사실은 URL 원문 대조·인용 필요).
- [ ] **Step 3: 후보별 실행** — 3개 앱 각각 `MKT_AUTO_MODEL=<후보> python3 tools/marketing_auto compare --app <id>`. 기록: 말투별 lint 통과까지 시도 수, 3회 실패 말투 수, 경고 전/후, 소요 시간.
- [ ] **Step 4: 기본 모델 결정** — 기준 순서: (1) 3회 실패 말투 수 최소 (2) 경고 후 수 최소 (3) 소요 시간. 결과 표와 함께 선정 문서에 기록하고 `config.py` 기본값 반영.
- [ ] **Step 5: (선택) Claude 대조** — `MKT_AUTO_LLM=command MKT_AUTO_LLM_CMD="claude -p"` 로 같은 compare 실행해 선정 문서에 한 줄 비교 추가.
- [ ] **Step 6: 전체 테스트** — `cd tools && python3 -m unittest discover -s marketing_auto/tests -t .` 통과, `cd tools/marketing && python3 -m unittest discover -s tests` 기존 결과 유지, `git status tools/marketing` 변경 없음.
- [ ] **Step 7: Commit** — `docs(marketing_auto): 로컬 모델 선정 결과와 사용법`
