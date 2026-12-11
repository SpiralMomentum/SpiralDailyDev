import 'package:utils/result/failure.dart' as utils;

import 'failure_kind.dart';

/// 한 종류의 에러에 대한 제목과 안내 문구.
class FailureText {
  const FailureText(this.title, this.message);

  final String title;
  final String message;
}

/// 에러 분류별 사용자 문구 묶음. 언어별로 교체할 수 있다.
class FailureMessages {
  const FailureMessages({required this.entries, required this.retryLabel});

  final Map<FailureKind, FailureText> entries;
  final String retryLabel;

  FailureText textOf(FailureKind kind) =>
      entries[kind] ?? entries[FailureKind.unknown]!;

  static const FailureMessages ko = FailureMessages(
    retryLabel: '재시도',
    entries: {
      FailureKind.noConnection:
          FailureText('연결 없음', '인터넷 연결을 확인한 뒤 다시 시도해 주세요.'),
      FailureKind.timeout:
          FailureText('응답 지연', '응답이 늦어지고 있습니다. 잠시 후 다시 시도해 주세요.'),
      FailureKind.server:
          FailureText('서버 오류', '서버에 문제가 있습니다. 잠시 후 다시 시도해 주세요.'),
      FailureKind.unauthorized:
          FailureText('인증 필요', '인증 정보가 유효하지 않습니다. 다시 로그인해 주세요.'),
      FailureKind.forbidden:
          FailureText('접근 불가', '이 정보에 접근할 권한이 없습니다.'),
      FailureKind.notFound:
          FailureText('찾을 수 없음', '요청한 정보를 찾을 수 없습니다.'),
      FailureKind.client:
          FailureText('요청 오류', '요청을 처리하지 못했습니다.'),
      FailureKind.serialization:
          FailureText('데이터 오류', '받은 데이터를 읽지 못했습니다. 잠시 후 다시 시도해 주세요.'),
      FailureKind.cancelled: FailureText('요청 취소', '요청이 취소되었습니다.'),
      FailureKind.network:
          FailureText('네트워크 오류', '네트워크 오류입니다. 연결 상태를 확인해 주세요.'),
      FailureKind.localStorage:
          FailureText('저장소 오류', '기기에 저장된 데이터를 처리하지 못했습니다.'),
      FailureKind.parsing:
          FailureText('데이터 오류', '데이터를 읽지 못했습니다.'),
      FailureKind.businessRule: FailureText('처리할 수 없음', '요청을 처리할 수 없습니다.'),
      FailureKind.unknown:
          FailureText('오류 발생', '예상치 못한 오류가 발생했습니다.'),
    },
  );

  static const FailureMessages en = FailureMessages(
    retryLabel: 'Retry',
    entries: {
      FailureKind.noConnection:
          FailureText('No connection', 'Check your internet connection and try again.'),
      FailureKind.timeout:
          FailureText('Slow response', 'The response is taking too long. Please try again shortly.'),
      FailureKind.server:
          FailureText('Server error', 'The server has a problem. Please try again shortly.'),
      FailureKind.unauthorized:
          FailureText('Sign-in required', 'Your credentials are no longer valid. Please sign in again.'),
      FailureKind.forbidden:
          FailureText('Access denied', 'You do not have permission to view this.'),
      FailureKind.notFound:
          FailureText('Not found', 'The requested information could not be found.'),
      FailureKind.client:
          FailureText('Request error', 'The request could not be processed.'),
      FailureKind.serialization:
          FailureText('Data error', 'The received data could not be read. Please try again shortly.'),
      FailureKind.cancelled: FailureText('Cancelled', 'The request was cancelled.'),
      FailureKind.network:
          FailureText('Network error', 'A network error occurred. Check your connection.'),
      FailureKind.localStorage:
          FailureText('Storage error', 'Stored data on this device could not be processed.'),
      FailureKind.parsing:
          FailureText('Data error', 'The data could not be read.'),
      FailureKind.businessRule:
          FailureText('Unable to proceed', 'The request cannot be processed.'),
      FailureKind.unknown:
          FailureText('Something went wrong', 'An unexpected error occurred.'),
    },
  );
}

/// [failure]를 SnackBar 등 한 줄 안내에 쓸 사용자 문구로 바꾼다.
///
/// 예외 문자열은 쓰지 않는다. [utils.BusinessRuleFailure]만 도메인 메시지를 그대로 쓴다.
String userMessageOf(
  utils.Failure failure, {
  FailureMessages messages = FailureMessages.ko,
}) {
  final kind = failureKindOf(failure);
  if (kind == FailureKind.businessRule) {
    final domainMessage = failure.message;
    if (domainMessage != null && domainMessage.isNotEmpty) return domainMessage;
  }
  return messages.textOf(kind).message;
}
