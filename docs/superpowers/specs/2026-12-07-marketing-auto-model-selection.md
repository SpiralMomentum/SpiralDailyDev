# marketing_auto 로컬 모델 선정 결과

측정일 2026-12-07. 기기: M1 Pro, RAM 32GB. ollama 0.40.21. temperature 0, seed 42.
후보 3개를 3개 앱 전체(`compare --app <id>`, 부분 집합 없음)로 실행했다. 9회 실행 합계가 모델당 최대 약 25분이어서 부분 집합은 쓰지 않았다.

## 결론

기본 모델은 `qwen3:14b`. 기준 (1) 3회 실패 말투 수 0 (후보 중 유일), (2) 경고 후 합계 38 (gemma3:12b 71, qwen3:8b 는 luck_insight 실행 오류로 비교 불가), (3) 소요 시간은 1164s 로 gemma3:12b 440s 보다 느리지만 앞선 두 기준이 우선이다.

## 라이선스 (원문 대조)

### Qwen3 8B / 14B: Apache 2.0
- https://huggingface.co/Qwen/Qwen3-14B , https://huggingface.co/Qwen/Qwen3-8B 모델 카드 `License: apache-2.0`
- https://www.apache.org/licenses/LICENSE-2.0 2절:
  > "Subject to the terms and conditions of this License, each Contributor hereby grants to You a perpetual, worldwide, non-exclusive, no-charge, royalty-free, irrevocable copyright license to reproduce, prepare Derivative Works of, publicly display, publicly perform, sublicense, and distribute the Work and such Derivative Works in Source or Object form."
- 'commercial' 을 직접 언급하는 조항은 없다. 이용 범위·사용자 수 제한이 없다. 재배포 시 라이선스 사본·고지 유지(4절).

### Gemma 3 12B: Gemma Terms of Use (Last modified: April 1, 2026)
- https://ai.google.dev/gemma/terms -> 301 -> https://gemma.ai/resources/terms/ (Appendix 에 Gemma 3 명시)
- 2.2절:
  > "You may use, reproduce, modify, Distribute, perform or display any of the Gemma Services only in accordance with the terms of this Agreement, and must not violate (or encourage or permit anyone else to violate) any term of this Agreement."
- 3.3절 출력물:
  > "Google claims no rights in Outputs you generate using Gemma. You and your users are solely responsible for Outputs and their subsequent uses."
- 'commercial' 을 직접 허용·금지하는 문장은 없다. 금지 용도 정책(https://gemma.ai/resources/prohibited-use/)이 계약에 편입되고, 구글이 위반 판단 시 원격 제한 권리를 가진다(3.2절).
- Ollama 라이브러리 페이지는 두 모델 모두 라이선스 원문을 싣지 않고 링크만 둔다.

판정: 3개 모두 원문상 이 용도(로컬 마케팅 카피 생성)를 막는 조항이 없어 후보 유지. 동률이면 표준 오픈소스 라이선스인 Qwen3 우선.

## 실행 결과

시간은 `compare` 명령 전체의 실측 벽시계 초(전 렌더 포함). "시도"는 말투별 lint 통과까지 생성 시도 수(최대 3). "3회 실패"는 3회 안에 통과하지 못한 말투 수. 경고는 조합 렌더 후 측정한 경고 총합(전 = 자동 수정 전, 후 = 수정 후). 기존 구조 기준선 경고는 daily_memo 8, luck_insight 28, world_of_beast 34.

### qwen3:8b

| 앱 | 말투별 시도 | 3회 실패 | 경고 전 -> 후 | 조합 수 | 시간(s) |
|---|---|---|---|---|---|
| daily_memo | mutter 1, maker 3, question 1, facts 1 | 1 (maker) | 6 -> 2 | 18 | 290 |
| luck_insight | (실행 오류) | - | - | - | 826 |
| world_of_beast | mutter 3, facts 1 | 1 (mutter) | 20 -> 5 | 17 | 339 |

luck_insight: `모델 실행 오류: ollama 응답 시간 초과(600s)` 로 중단, run.json 없음. 826s = 정상 호출 약 226s + 시간 초과 600s. 합계 시간 1455s.

### qwen3:14b

| 앱 | 말투별 시도 | 3회 실패 | 경고 전 -> 후 | 조합 수 | 시간(s) |
|---|---|---|---|---|---|
| daily_memo | mutter 1, maker 1, question 1, facts 1 | 0 | 40 -> 2 | 25 | 514 |
| luck_insight | mutter 2, facts 2 | 0 | 28 -> 26 | 32 | 323 |
| world_of_beast | mutter 1, facts 3 | 0 | 34 -> 10 | 32 | 327 |

합계: 3회 실패 0, 경고 후 38, 시간 1164s.

### gemma3:12b

| 앱 | 말투별 시도 | 3회 실패 | 경고 전 -> 후 | 조합 수 | 시간(s) |
|---|---|---|---|---|---|
| daily_memo | mutter 1, maker 2, question 1, facts 1 | 0 | 23 -> 11 | 25 | 172 |
| luck_insight | mutter 3, facts 1 | 1 (mutter) | 14 -> 13 | 17 | 95 |
| world_of_beast | mutter 2, facts 1 | 0 | 48 -> 47 | 32 | 173 |

합계: 3회 실패 1, 경고 후 71, 시간 440s.

### 비교 기준 순서 적용

| 모델 | (1) 3회 실패 | (2) 경고 후 합계 | (3) 시간 합계(s) |
|---|---|---|---|
| qwen3:14b | 0 | 38 | 1164 |
| gemma3:12b | 1 | 71 | 440 |
| qwen3:8b | 2 + luck_insight 오류 | 7 (luck_insight 제외, 비교 불가) | 1455 |

## 해석 시 주의

- "경고 전" 은 모델이 만든 카피 기준이라 모델마다 다르다(daily_memo 6, 40, 23). 기준선(기존 카피 8)과 직접 비교하는 값은 "후" 이다.
- 3회 실패한 말투는 그 말투의 조합이 빠지므로 조합 수가 줄어든다(qwen3:8b world_of_beast 17, gemma3:12b luck_insight 17, 완주한 경우 25 또는 32). 경고 합계는 조합 수가 다르면 엄밀히 동일 조건이 아니다.
- gemma3:12b 는 경고가 줄지 않고 늘었다: daily_memo 기준선 8 -> 11 (caption_overflow 8건 새로 발생), world_of_beast 34 -> 47 (caption_overflow 42건). 자막 길이를 못 맞춘다.
- luck_insight 는 완주한 두 모델 모두 `side_margin` 이 남는다(qwen3:14b 26건, gemma3:12b 13건). 운영 규칙상 에스컬레이션 보고 대상이며 수정 대상이 아니다. 기준선도 28건(side_margin 26, visible_height 2)이다.
- qwen3 응답: ollama 0.40.21 `/api/chat` 은 사고 내용을 `message.thinking` 으로 분리하고 `message.content` 에는 `<think>` 가 없다(테스트 호출: thinking 524자, content 에 태그 없음, 9.97s). JSON 추출이 깨지지 않아 `llm/` 코드는 바꾸지 않았다. qwen3:8b luck_insight 의 600s 초과 원인은 측정하지 않았다.
- 각 실행은 모델별 캐시에서 처음 돌렸다(캐시 키에 모델 포함). 같은 입력 재실행은 시간이 크게 짧아진다.

## Claude 대조 (daily_memo, 1회)

`MKT_AUTO_LLM=command MKT_AUTO_LLM_CMD="claude -p"` 로 `compare --app daily_memo`: 4개 말투 모두 시도 1회로 통과, 3회 실패 0, 경고 8 -> 1 (조합 25), 카피 생성 `copy` 50s / compare 46s(캐시 사용). qwen3:14b 는 같은 앱에서 경고 후 2, 514s.

## 반영

- `tools/marketing_auto/config.py` 의 `MKT_AUTO_MODEL` 기본값을 `qwen3:14b` 로 설정, `tests/test_config.py` 기대값 갱신.
- 설치·사용법은 `tools/marketing_auto/README.md`.
