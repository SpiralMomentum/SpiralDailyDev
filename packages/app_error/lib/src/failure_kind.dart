import 'package:networking/networking.dart' as net;
import 'package:utils/result/failure.dart' as utils;

/// 사용자에게 보여 줄 에러 분류.
///
/// 예외 문자열이나 메시지 내용이 아니라 Failure의 타입으로만 결정한다.
enum FailureKind {
  noConnection,
  timeout,
  server,
  unauthorized,
  forbidden,
  notFound,
  client,
  serialization,
  cancelled,

  /// 원인을 알 수 없는 네트워크 실패 (타입 정보가 없는 [utils.NetworkFailure] 포함).
  network,
  localStorage,
  parsing,
  businessRule,
  unknown,
}

/// [failure]를 [FailureKind]로 분류한다.
FailureKind failureKindOf(utils.Failure failure) {
  if (failure is net.NetworkFailure) {
    switch (failure.type) {
      case net.NetworkFailureType.noConnection:
        return FailureKind.noConnection;
      case net.NetworkFailureType.timeout:
        return FailureKind.timeout;
      case net.NetworkFailureType.server:
        return FailureKind.server;
      case net.NetworkFailureType.unauthorized:
        return FailureKind.unauthorized;
      case net.NetworkFailureType.forbidden:
        return FailureKind.forbidden;
      case net.NetworkFailureType.notFound:
        return FailureKind.notFound;
      case net.NetworkFailureType.client:
        return FailureKind.client;
      case net.NetworkFailureType.serialization:
        return FailureKind.serialization;
      case net.NetworkFailureType.cancelled:
        return FailureKind.cancelled;
      case net.NetworkFailureType.unknown:
        return FailureKind.network;
    }
  }
  if (failure is utils.NetworkFailure) return FailureKind.network;
  if (failure is utils.LocalStorageFailure) return FailureKind.localStorage;
  if (failure is utils.ParsingFailure) return FailureKind.parsing;
  if (failure is utils.BusinessRuleFailure) return FailureKind.businessRule;
  return FailureKind.unknown;
}
