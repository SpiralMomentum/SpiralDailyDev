# marketing_auto

에이전트 개입을 최소화한 마케팅 소재 생성 파이프라인. 렌더링은 기존 `tools/marketing/` 을 import 해서 쓰며(수정하지 않음), 이 패키지는 그 위에서 구동만 한다.

## 설치

```bash
brew install ollama
brew services start ollama          # 또는 ollama serve
ollama pull qwen3:14b               # 기본 모델 (9.3GB)
pip install -r tools/marketing/requirements.txt   # PyYAML, Pillow, imageio-ffmpeg
```

기본 모델 선정 근거는 `docs/superpowers/specs/2026-12-07-marketing-auto-model-selection.md`.

## 사용법

```bash
python3 tools/marketing_auto compare --app daily_memo   # 생성 -> 자동 수정 -> 렌더 -> 전후 비교 리포트
python3 tools/marketing_auto run --app luck_insight     # 리포트 없이 소재만
python3 tools/marketing_auto copy --app world_of_beast  # 카피만 stdout
python3 tools/marketing_auto compare --app daily_memo --only mutter:text_only   # 조합 일부만
MKT_AUTO_MODEL=gemma3:12b python3 tools/marketing_auto compare --app daily_memo # 모델 교체
MKT_AUTO_LLM=command MKT_AUTO_LLM_CMD="claude -p" python3 tools/marketing_auto compare --app daily_memo
```

- stdout: JSON 한 줄, 로그: stderr
- 종료 코드: 0 경고 없음, 1 경고 남음 또는 실행 오류, 2 입력 오류 또는 모델 사용 불가 (compare 는 리포트를 만들면 0)
- 산출물: `work/`, `out/` (gitignore). `out/<app>/` 은 실행마다 덮어쓴다.
- 응답 캐시는 `work/llm_cache` 에 모델별로 따로 쌓인다.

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
cd tools && python3 -m unittest marketing_auto.tests.test_config -v
```
