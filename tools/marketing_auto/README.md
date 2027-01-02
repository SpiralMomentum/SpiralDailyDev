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

## 고급형 스타일 (`premium/`)

기존 스타일과 같은 경로(정리 -> 자동 수정 -> 렌더)를 쓰고, `premium/styles.py` 의 `PREMIUM_STYLES` 에 정의한다. 스타일에 `look` 이 있을 때만 배경, 캡션, 화면을 새로 그리므로 기존 스타일의 결과는 바뀌지 않는다.

| 이름 | 모양 |
|---|---|
| `premium_flow` | 네 장을 가로지르는 물결 배경, 흰 테 기기, 가운데 정렬 |
| `premium_editorial` | 종이 바탕, 명조 제목, 큰 숫자, 오른쪽 끝에 붙은 화면 |
| `premium_studio3d` | 네 장 모두 각도가 다른 두께 있는 입체 기기 |
| `premium_popout` | 브랜드 색 전면 바탕, 화면의 한 덩어리가 기기 앞으로 커져 나옴 |
| `premium_night` | 어두운 바탕에 이어지는 빛, 앞뒤로 겹친 기기 두 대 |

```bash
python3 tools/marketing_auto run --app daily_memo --only facts:premium_flow --only facts:premium_studio3d
```

카피 파일에 `combos` 가 있는 앱(daily_memo)은 `--only` 로 지목할 때만, 없는 앱은 기본 실행에도 포함된다.

글꼴은 `assets/fonts/` 에 원본 그대로 두며 둘 다 SIL OFL 1.1 (상업적 사용과 재배포 허용, 글꼴 단독 판매 금지)이다.

| 파일 | 출처 | 라이선스 |
|---|---|---|
| `PretendardVariable.ttf` | https://github.com/orioncactus/pretendard | `Pretendard-LICENSE.txt` |
| `Hahmlet.ttf` | https://github.com/google/fonts/tree/main/ofl/hahmlet | `Hahmlet-OFL.txt` |

## 웹 서비스 (`web/`, `sites/`)

앱 대신 웹사이트를 홍보할 때 쓴다. 휴대폰 크기 화면은 기존 스타일에 그대로 들어가고, PC 크기 화면은 `web_*` 스타일이 브라우저 창에 담는다.

```bash
python3 -m pip install -r tools/marketing_auto/requirements-web.txt   # 촬영할 때만 필요
python3 tools/marketing_auto shoot --app my_site --url https://example.com   # 처음: 첫 화면과 같은 사이트의 링크 3개까지 촬영, 초안 작성
python3 tools/marketing_auto shoot --app gyubgames                           # 다시 촬영 (capture.yaml 대로)
python3 tools/marketing_auto run --app gyubgames --only facts:web_duo
```

새 사이트는 촬영한 뒤 `facts/<id>.yaml` 에 사실을 직접 적어야 카피를 만들 수 있다. `sites/<id>/profile.yaml` 의 이름, 색, 화면 이름도 확인한다.

| 파일 | 내용 |
|---|---|
| `sites/<id>/profile.yaml` | 이름, 주소, 브랜드 색, 화면 이름. 로고는 없어도 되며 그때는 주소만 쓴다 |
| `sites/<id>/capture.yaml` | 찍을 경로와 동작(`click`, `wait`, `js`), 난수 고정(`seed`), 잘리면 안 되는 부분(`focus`) |
| `sites/<id>/shots/` | `<번호>_<이름>.png` 휴대폰 390x844, `pc_<번호>_<이름>.png` PC 1000x680 |

| 스타일 | 모양 |
|---|---|
| `web_window` | 이어지는 물결 위에 브라우저 창 |
| `web_duo` | 브랜드 색 바탕에 PC 와 휴대폰 |
| `web_studio3d` | 네 장 모두 각도가 다른 두께 있는 창 |
| `web_night` | 어두운 바탕에 PC 와 휴대폰 |

- 기본 실행은 고급형 5종과 `web_*` 4종이다. 기존 15종은 `--only` 로 지목한다. `web_*` 는 앱에는 쓸 수 없다.
- 9:16 은 모든 `web_*` 스타일이 PC 아래에 휴대폰을 함께 둔다. 휴대폰이 PC 내용을 20% 넘게 가리면 경고한다.
- 웹 카피에는 '앱', '설치', '다운로드' 를 쓸 수 없다. 기존 카피가 없어 `compare` 는 지원하지 않는다.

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
cd tools/marketing && python3 -m unittest discover -s tests -t .         # 기존 렌더러
```

`test_rules` 는 `python3 -m template ...` 을 하위 프로세스로 실행하므로, PyYAML 이 있는 인터프리터(활성화한 가상환경)가 PATH 맨 앞에 있어야 통과한다.
