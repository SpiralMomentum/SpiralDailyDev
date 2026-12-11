# app_bootstrap

앱 `main()`의 공통 시작 절차(에러 zone, `FlutterError.onError`, 로그 출력 설정)를 제공한다.
모노레포 앱 7개(`adage_spark`, `daily_memo`, `film_archive`, `news_reader`,
`spiral_trade_show`, `world_field_guide`, `world_of_beast`)에서 각자 구현하던 코드를 대체한다.

```dart
void main() => bootstrapApp(
      setup: ServiceLocator.setup,
      appBuilder: () => const MyApp(),
    );
```

## 확장 지점
- `logOutputs`: 기본값은 `ConsoleLogOutput` + `CrashReportLogOutput`.
- `onFlutterError`, `onUncaughtError`: 기본 로깅 이후 추가 처리(예: Crashlytics 전송).
- `setup`, `appBuilder`는 비동기 가능. 초기 라우트처럼 setup 결과에 의존하는 값은 `appBuilder`에서 계산한다.

## 포함하지 않는 것
- 서비스 로케이터 등록: 앱별로 `get_it` 메이저 버전이 달라(7/8/9) 이 패키지가 `get_it`에 의존하면 버전 충돌이 생긴다.
