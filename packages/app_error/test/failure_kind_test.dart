import 'package:app_error/app_error.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:networking/networking.dart' as net;
import 'package:utils/result/failure.dart' as utils;

void main() {
  group('failureKindOf', () {
    test('networking의 NetworkFailureType을 FailureKind로 1:1 분류한다', () {
      final expected = {
        net.NetworkFailureType.timeout: FailureKind.timeout,
        net.NetworkFailureType.noConnection: FailureKind.noConnection,
        net.NetworkFailureType.server: FailureKind.server,
        net.NetworkFailureType.client: FailureKind.client,
        net.NetworkFailureType.unauthorized: FailureKind.unauthorized,
        net.NetworkFailureType.forbidden: FailureKind.forbidden,
        net.NetworkFailureType.notFound: FailureKind.notFound,
        net.NetworkFailureType.serialization: FailureKind.serialization,
        net.NetworkFailureType.cancelled: FailureKind.cancelled,
        net.NetworkFailureType.unknown: FailureKind.network,
      };
      for (final entry in expected.entries) {
        expect(
          failureKindOf(net.NetworkFailure(type: entry.key)),
          entry.value,
          reason: '${entry.key}',
        );
      }
    });

    test('타입 정보가 없는 utils.NetworkFailure는 network로 분류한다', () {
      expect(
        failureKindOf(const utils.NetworkFailure(message: 'x')),
        FailureKind.network,
      );
    });

    test('나머지 Failure 계열을 분류한다', () {
      expect(failureKindOf(const utils.LocalStorageFailure()),
          FailureKind.localStorage);
      expect(failureKindOf(const utils.ParsingFailure()), FailureKind.parsing);
      expect(failureKindOf(const utils.BusinessRuleFailure()),
          FailureKind.businessRule);
    });
  });

  group('FailureMessages', () {
    test('ko, en 모두 모든 FailureKind의 문구를 갖는다', () {
      for (final messages in [FailureMessages.ko, FailureMessages.en]) {
        for (final kind in FailureKind.values) {
          expect(messages.entries.containsKey(kind), isTrue, reason: '$kind');
        }
      }
    });
  });
}
