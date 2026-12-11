import 'dart:async';

import 'package:app_logging/app_logging.dart';
import 'package:flutter/widgets.dart';

/// Flutter 프레임워크 에러를 추가로 처리하는 훅.
typedef FlutterErrorHook = void Function(FlutterErrorDetails details);

/// zone에서 잡히지 않은 에러를 추가로 처리하는 훅.
typedef UncaughtErrorHook = void Function(Object error, StackTrace stackTrace);

/// 앱 시작 절차를 한 곳에서 처리한다.
///
/// 순서:
/// 1. [AppLogger.outputs]를 [logOutputs]로 설정한다.
/// 2. 에러 zone을 열고 그 안에서 `WidgetsFlutterBinding.ensureInitialized()`와
///    [setup]을 실행한다. binding과 `runApp`이 같은 zone에서 실행된다.
/// 3. [FlutterError.onError]를 설치한다. 기본 동작은 `presentError` 호출 후
///    [AppLogger]로 기록하는 것이며, [onFlutterError]는 그 뒤에 추가로 실행된다.
/// 4. [appBuilder]가 만든 위젯으로 `runApp`을 호출한다.
///
/// zone에서 잡히지 않은 에러는 [AppLogger]로 기록한 뒤 [onUncaughtError]를 실행한다.
///
/// ```dart
/// void main() => bootstrapApp(
///       setup: ServiceLocator.setup,
///       appBuilder: () => const MyApp(),
///     );
/// ```
void bootstrapApp({
  required FutureOr<void> Function() setup,
  required FutureOr<Widget> Function() appBuilder,
  List<LogOutput>? logOutputs,
  String tag = 'Main',
  FlutterErrorHook? onFlutterError,
  UncaughtErrorHook? onUncaughtError,
}) {
  AppLogger.outputs = logOutputs ?? defaultLogOutputs();
  final logger = AppLogger(tag: tag);

  runZonedGuarded<Future<void>>(
    () async {
      WidgetsFlutterBinding.ensureInitialized();

      await setup();

      FlutterError.onError = (details) {
        FlutterError.presentError(details);
        logger.error(
          'FlutterError: ${details.exceptionAsString()}',
          error: details.exception,
          stackTrace: details.stack,
        );
        onFlutterError?.call(details);
      };

      runApp(await appBuilder());
    },
    (error, stackTrace) {
      logger.error(
        'Uncaught error: $error',
        error: error,
        stackTrace: stackTrace,
      );
      onUncaughtError?.call(error, stackTrace);
    },
  );
}

/// 콘솔과 [CrashReporter]로 기록하는 기본 로그 출력 구성.
List<LogOutput> defaultLogOutputs() => [
      const ConsoleLogOutput(),
      const CrashReportLogOutput(),
    ];
