import 'package:utils/result/failure.dart' as utils;

import '../core/network_failure.dart';

/// 서비스 상태 문제(일시적 장애)로 볼 수 있는 실패인지 판단한다.
///
/// 타임아웃, 연결 불가, 서버 오류(5xx)만 해당한다. 인증/권한/404/4xx 같은
/// 요청 자체의 문제는 해당하지 않는다. [NetworkFailureType]으로만 판단하며
/// 메시지 문자열은 보지 않는다.
bool isTransientFailure(utils.Failure failure) {
  if (failure is! NetworkFailure) return false;
  switch (failure.type) {
    case NetworkFailureType.timeout:
    case NetworkFailureType.noConnection:
    case NetworkFailureType.server:
      return true;
    case NetworkFailureType.client:
    case NetworkFailureType.unauthorized:
    case NetworkFailureType.forbidden:
    case NetworkFailureType.notFound:
    case NetworkFailureType.serialization:
    case NetworkFailureType.cancelled:
    case NetworkFailureType.unknown:
      return false;
  }
}

/// 자동 재시도 대상인지 판단한다.
///
/// 연결 불가는 즉시 재시도해도 회복 가능성이 낮아 제외하고,
/// 타임아웃과 서버 오류만 자동 재시도한다.
bool shouldAutoRetry(utils.Failure failure) {
  if (failure is! NetworkFailure) return false;
  return failure.type == NetworkFailureType.timeout ||
      failure.type == NetworkFailureType.server;
}

/// 사용자에게 수동 재시도 버튼을 보여 줄 가치가 있는지 판단한다.
///
/// 같은 요청을 다시 보내도 결과가 같은 실패(인증, 권한, 404, 4xx)는 제외한다.
bool isManuallyRetryable(utils.Failure failure) {
  if (failure is NetworkFailure) {
    switch (failure.type) {
      case NetworkFailureType.unauthorized:
      case NetworkFailureType.forbidden:
      case NetworkFailureType.notFound:
      case NetworkFailureType.client:
        return false;
      case NetworkFailureType.timeout:
      case NetworkFailureType.noConnection:
      case NetworkFailureType.server:
      case NetworkFailureType.serialization:
      case NetworkFailureType.cancelled:
      case NetworkFailureType.unknown:
        return true;
    }
  }
  return true;
}
