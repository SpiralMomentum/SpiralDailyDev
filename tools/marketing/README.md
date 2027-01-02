# 마케팅 허브

소재 생성부터 승인, 게시, 지표까지 한 흐름으로 다룬다. 승인된 홍보물만 게시되며, 승인 뒤 내용이 바뀌면 승인이 취소된다.

```
compose -> draft -> submit -> pending -> approve -> approved -> publish / run-due -> published
                                                       수동 채널: -> manual_ready -> (직접 올린 뒤) published
게시 여부가 불확실하면 needs_check. 자동 재시도하지 않으므로 채널에서 확인하고 resolve 로 확정한다.
```

## 시작

```bash
cd tools/marketing
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python admin --demo --open      # 계정 없이 예시로 둘러보기 (외부 호출 차단)
```

## 토큰 넣기

어드민(`.venv/bin/python admin --open`)의 "채널·토큰" 화면에서 입력, 로그인 발급, 만료 확인, 갱신, 연결 해제를 모두 할 수 있다.
값은 `.env`(gitignore, 권한 600)에만 저장되고 화면에는 설정 여부만 나온다. 어드민은 실행할 때 나온 주소로만 열리므로 그 주소를 공유하지 않는다.

터미널에서 하려면:

1. `env.example` 에서 쓸 채널의 줄만 `.env` 로 옮기고 값을 채운다.
2. YouTube, X, LinkedIn, Pinterest 는 앱 ID/시크릿만 넣고 로그인하면 토큰이 저장된다: `.venv/bin/python hub login youtube`
3. 연결 확인(읽기 전용): `.venv/bin/python hub check telegram`, 전체 현황: `hub channels`

## 사용

```bash
.venv/bin/python hub import-legacy                 # 2026-11 에 올린 7건 가져오기 (1회)
.venv/bin/python hub compose --app daily_memo --channels all --link https://... --submit
.venv/bin/python admin --open                      # 미리보기, 승인, 편집, 게시
.venv/bin/python hub worker                        # 예약 게시와 Slack 승인을 계속 처리
.venv/bin/python hub tokens                        # 만료 현황
.venv/bin/python hub refresh                       # 7일 안에 만료되는 토큰 갱신
.venv/bin/python hub metrics                       # 지표 수집
.venv/bin/python hub package <id>                  # 수동 채널용 폴더
.venv/bin/python hub delete <id> --yes             # 게시물 삭제 (지원하는 채널만)
```

모델이 쓴 문구는 사실과 다를 수 있다. 사람이 읽고 승인한다.

## 구조

| 위치 | 역할 |
|---|---|
| `hub/contract.py`, `registry.py` | 채널 규약. `channels/<id>.py` 를 추가하면 CLI 와 어드민에 자동 등록 |
| `hub/store.py`, `engine.py` | 상태(`state/`, gitignore)와 게시 경로 |
| `hub/slack.py`, `runner.py`, `tokens.py`, `metrics.py` | 승인, 예약, 토큰, 지표 |
| `hub/compose/`, `package.py` | 문구·소재 초안, 수동 채널 폴더 |
| `admin/` | 로컬 어드민 (127.0.0.1 전용) |
| `instagram/`, `threads/` | 기존 CLI. `post` 명령은 승인 절차를 거치지 않으므로 허브를 쓴다 |

GitHub Actions 예약 실행 준비는 `.github/workflows/marketing.yaml` 상단을 따른다. 상태는 비공개 저장소에 둔다.

환경변수: `MKT_ENV_FILE`(.env 위치), `MKT_STATE_DIR`(상태 폴더 위치)

테스트: `.venv/bin/python -m unittest discover -s tests -t .`
