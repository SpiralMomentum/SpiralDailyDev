import 'package:networking/networking.dart';
import 'package:test/test.dart';

NetworkFailure _failure(NetworkFailureType type, {String? message}) =>
    NetworkFailure(type: type, message: message);

void main() {
  group('isTransientFailure', () {
    test('타임아웃, 연결 불가, 서버 오류만 일시적 장애로 본다', () {
      expect(isTransientFailure(_failure(NetworkFailureType.timeout)), isTrue);
      expect(
          isTransientFailure(_failure(NetworkFailureType.noConnection)), isTrue);
      expect(isTransientFailure(_failure(NetworkFailureType.server)), isTrue);
    });

    test('요청 자체의 문제는 일시적 장애가 아니다', () {
      for (final type in [
        NetworkFailureType.client,
        NetworkFailureType.unauthorized,
        NetworkFailureType.forbidden,
        NetworkFailureType.notFound,
        NetworkFailureType.serialization,
        NetworkFailureType.cancelled,
        NetworkFailureType.unknown,
      ]) {
        expect(isTransientFailure(_failure(type)), isFalse, reason: '$type');
      }
    });

    test('NetworkFailure가 아니면 false', () {
      expect(isTransientFailure(const ParsingFailure(message: 'x')), isFalse);
    });

    test('메시지에 숫자 5나 timeout이 있어도 타입만 본다', () {
      final failure = _failure(NetworkFailureType.client,
          message: 'timeout on port 8085');
      expect(isTransientFailure(failure), isFalse);
      expect(shouldAutoRetry(failure), isFalse);
    });
  });

  group('shouldAutoRetry', () {
    test('타임아웃과 서버 오류만 자동 재시도한다', () {
      expect(shouldAutoRetry(_failure(NetworkFailureType.timeout)), isTrue);
      expect(shouldAutoRetry(_failure(NetworkFailureType.server)), isTrue);
      expect(shouldAutoRetry(_failure(NetworkFailureType.noConnection)), isFalse);
      expect(shouldAutoRetry(_failure(NetworkFailureType.notFound)), isFalse);
    });
  });

  group('isManuallyRetryable', () {
    test('결과가 같은 실패는 수동 재시도 대상이 아니다', () {
      for (final type in [
        NetworkFailureType.unauthorized,
        NetworkFailureType.forbidden,
        NetworkFailureType.notFound,
        NetworkFailureType.client,
      ]) {
        expect(isManuallyRetryable(_failure(type)), isFalse, reason: '$type');
      }
    });

    test('일시적 실패와 알 수 없는 실패는 수동 재시도할 수 있다', () {
      expect(isManuallyRetryable(_failure(NetworkFailureType.timeout)), isTrue);
      expect(isManuallyRetryable(_failure(NetworkFailureType.unknown)), isTrue);
      expect(isManuallyRetryable(const LocalStorageFailure()), isTrue);
    });
  });
}
