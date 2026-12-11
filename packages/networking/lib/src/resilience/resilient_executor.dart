import 'dart:math' as math;

import 'package:utils/result/failure.dart' as utils;
import 'package:utils/result/result.dart';

import '../core/network_failure.dart';
import 'circuit_breaker.dart';
import 'retry_policy.dart';

/// 지수 백오프 재시도와 서킷 브레이커를 함께 적용하는 실행기.
///
/// - 재시도 대상은 [shouldRetry]로 결정한다. 기본값은 타임아웃/서버 오류([shouldAutoRetry]).
/// - 서킷 브레이커에는 서비스 상태 문제([isTransientFailure])만 실패로 기록한다.
///   404나 4xx처럼 요청 자체의 문제는 서킷을 열지 않는다.
class ResilientExecutor {
  ResilientExecutor({
    CircuitBreaker? circuitBreaker,
    bool Function(utils.Failure failure)? shouldRetry,
  })  : _circuitBreaker = circuitBreaker ?? CircuitBreaker(),
        _shouldRetry = shouldRetry ?? shouldAutoRetry;

  final CircuitBreaker _circuitBreaker;
  final bool Function(utils.Failure failure) _shouldRetry;

  CircuitBreaker get circuitBreaker => _circuitBreaker;

  /// [call]을 재시도와 서킷 브레이커로 보호하여 실행한다.
  ///
  /// - [maxRetries]: 최초 시도 이후 최대 재시도 횟수 (기본 3)
  /// - [initialDelay]: 첫 재시도 전 대기 시간 (기본 1초)
  /// - [backoffMultiplier]: 재시도마다 곱해지는 지연 배율 (기본 2)
  Future<Result<T>> run<T>(
    Future<Result<T>> Function() call, {
    int maxRetries = 3,
    Duration initialDelay = const Duration(seconds: 1),
    double backoffMultiplier = 2.0,
  }) async {
    if (_circuitBreaker.isOpen) {
      return ErrorResult<T>(
        const NetworkFailure(
          type: NetworkFailureType.server,
          message: '서비스가 일시적으로 불안정합니다.',
        ),
      );
    }

    Result<T>? lastResult;
    for (var attempt = 0; attempt <= maxRetries; attempt++) {
      lastResult = await call();
      final failure = lastResult.failureOrNull;
      if (failure == null) {
        _circuitBreaker.recordSuccess();
        return lastResult;
      }

      if (isTransientFailure(failure)) {
        _circuitBreaker.recordFailure();
      }

      if (attempt < maxRetries && _shouldRetry(failure)) {
        final delayMs = (initialDelay.inMilliseconds *
                math.pow(backoffMultiplier, attempt))
            .round();
        await Future<void>.delayed(Duration(milliseconds: delayMs));
      } else {
        break;
      }
    }
    return lastResult!;
  }
}
