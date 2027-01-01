# marketing_auto

에이전트 개입을 최소화한 마케팅 소재 생성 파이프라인. 렌더링은 기존 `tools/marketing/` 을 import 해서 쓰며(수정하지 않음), 이 패키지는 그 위에서 구동만 한다.

## 설치

```bash
brew install ollama
brew services start ollama          # 또는 ollama serve
ollama pull qwen3:14b               # 기본 모델 (9.3GB)
```

Python 의존성(PyYAML, Pillow, imageio-ffmpeg)은 가상환경에 설치한다. Homebrew Python 은 시스템 `pip` 설치를 막고(PEP 668), `pip` 와 `python3` 가 다른 인터프리터일 수 있다. 저장소 루트에서:

```bash
python3 -m venv tools/marketing_auto/.venv        # .venv/ 는 gitignore 대상
. tools/marketing_auto/.venv/bin/activate
python3 -m pip install -r tools/marketing/requirements.txt
```

이후 모든 명령(사용법, 테스트)은 이 가상환경을 활성화한 셸에서 실행한다. PyYAML 이 없으면 `ModuleNotFoundError: No module named 'yaml'` 로 시작 단계에서 끝난다.

기본 모델 선정 근거는 `docs/superpowers/specs/2026-12-07-marketing-auto-model-selection.md`.

## 사용법

```bash
python3 tools/marketing_auto compare --app daily_memo   # 생성 -> 자동 수정 -> 렌더 -> 전후 비교 리포트
python3 tools/marketing_auto run --app luck_insight     # 리포트 없이 소재만
python3 tools/marketing_auto copy --app world_of_beast  # 카피만 stdout
python3 tools/marketing_auto compare --app daily_memo --only mutter:text_only   # 조합 일부만
python3 tools/marketing_auto run --app daily_memo --raw-layout   # 템플릿 정리를 끄고 모델이 낸 그대로 배치 (비교용)
MKT_AUTO_MODEL=gemma3:12b python3 tools/marketing_auto compare --app daily_memo # 모델 교체
MKT_AUTO_LLM=command MKT_AUTO_LLM_CMD="claude -p" python3 tools/marketing_auto compare --app daily_memo
```

- stdout: JSON 한 줄, 로그: stderr
- 종료 코드: 0 경고 없음, 1 경고 남음 또는 실행 오류, 2 입력 오류 또는 모델 사용 불가 (compare 는 리포트를 만들면 0)
- 산출물: `work/`, `out/` (gitignore). `out/<app>/` 은 실행마다 덮어쓴다.
- 응답 캐시는 `work/llm_cache` 에 모델별로 따로 쌓인다.

## 템플릿 정리 (`normalize/`)

모델은 문구와 '어느 화면인지' 만 정하고, 모양은 코드가 정한다. 어떤 모델을 쓰든 배치가 같아지게 하는 층이다. 글자는 바꾸지 않는다.

| 항목 | 규칙 |
|---|---|
| 제목 | 줄바꿈이 없으면 두 줄로 나누고(7자 미만은 한 줄), 강조가 없으면 한 구절을 고른다. 세 줄이 되면 한 벌의 글자 크기를 함께 줄인다 (72 -> 최소 56px) |
| 한 줄 제목 | 캡션을 한 줄만큼 내려 본문과 카드 위치를 다른 장과 맞춘다 |
| 본문 | 강조와 줄바꿈을 없앤다 |
| 크롭 | 글자나 앱바 띠가 잘리지 않는 자리에서만 시작하고, 앞 장과 겹치지 않는 부분을 먼저 고른다 |
| 화면 수 | 나란히 놓지 않는다. 겹침 스타일은 항상 서로 다른 스크린샷 두 장이다 |
| 쪽 번호 | 제목과 겹쳐서 끈다 |

3D 스타일(`cover_3d`, `cover_3d_dark`, `cover_3d_stack`)은 네 장 모두 입체다. 기존 렌더러는 표지(와 마지막 장)만 입체이므로 `styles.py` 에서 덮어쓴다. `--raw-layout` 은 기존 각도를 쓴다.

`run.json` 의 `warnings_initial` 은 모델이 낸 그대로 쟀을 때, `warnings` 는 정리와 수정을 거친 뒤의 값이다. 한계: 9:16 에서 내용이 적은 화면은 빈 구간 경고가 남는다.

## 설정

기본값 < `tools/marketing_auto/.env` < 환경변수.

| 키 | 기본값 |
|---|---|
| `MKT_AUTO_LLM` | `ollama` |
| `MKT_AUTO_MODEL` | `qwen3:14b` |
| `MKT_AUTO_OLLAMA_HOST` | `http://localhost:11434` |
| `MKT_AUTO_LLM_CMD` | (빈 값) |
| `MKT_AUTO_SEED` | `42` |

## 테스트

```bash
cd tools && python3 -m unittest discover -s marketing_auto/tests -t .   # 전체
cd tools && python3 -m unittest marketing_auto.tests.test_config -v      # 하나만
cd tools/marketing && python3 -m unittest discover -s tests              # 기존 렌더러
```

`test_rules` 는 `python3 -m template ...` 을 하위 프로세스로 실행하므로, PyYAML 이 있는 인터프리터(활성화한 가상환경)가 PATH 맨 앞에 있어야 통과한다.
