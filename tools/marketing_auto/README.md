# marketing_auto

에이전트 개입을 최소화한 마케팅 소재 생성 파이프라인. 렌더링은 기존 `tools/marketing/` 을 import 해서 쓰며(수정하지 않음), 이 패키지는 그 위에서 구동만 한다.

## 사용법 (초안)

```bash
python3 tools/marketing_auto run ...      # 소재 생성 (구현 예정)
python3 tools/marketing_auto copy ...     # 카피 생성 (구현 예정)
python3 tools/marketing_auto compare ...  # 비교 (구현 예정)
```

- stdout: JSON 한 줄, 로그: stderr
- 산출물: `work/`, `out/` (gitignore)

## 설정

기본값 < `tools/marketing_auto/.env` < 환경변수.

| 키 | 기본값 |
|---|---|
| `MKT_AUTO_LLM` | `ollama` |
| `MKT_AUTO_MODEL` | (빈 값) |
| `MKT_AUTO_OLLAMA_HOST` | `http://localhost:11434` |
| `MKT_AUTO_LLM_CMD` | (빈 값) |
| `MKT_AUTO_SEED` | `42` |

## 테스트

```bash
cd tools && python3 -m unittest marketing_auto.tests.test_config -v
```
