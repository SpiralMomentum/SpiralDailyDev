# app_error

`Failure`를 사용자에게 보여 줄 화면으로 바꾸는 공용 패키지.

- `failureKindOf(Failure)`: Failure 타입(`NetworkFailureType` 포함)으로만 분류한다. 메시지 문자열은 보지 않는다.
- `FailureMessages.ko` / `.en`: 분류별 제목과 안내 문구, 재시도 라벨.
- `ErrorView(failure:, onRetry:, compact:, messages:)`: 아이콘, 제목, 안내, 재시도 버튼.
  인증/권한/404/4xx는 같은 요청을 다시 보내도 달라지지 않으므로 재시도 버튼을 숨긴다.
- `EmptyView(icon:, message:, action:)`: 데이터 없음 화면.

예외 문자열(`e.toString()`)은 화면에 노출하지 않는다. `BusinessRuleFailure.message`만 도메인이 사용자용으로 작성한 문구라 그대로 보여 준다.

재시도와 서킷 브레이커 정책은 `networking`의 `ResilientExecutor`, `isManuallyRetryable`을 쓴다.
