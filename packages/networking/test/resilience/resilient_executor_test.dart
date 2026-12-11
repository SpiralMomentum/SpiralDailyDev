import 'package:networking/networking.dart';
import 'package:test/test.dart';

const _delay = Duration(milliseconds: 1);

ErrorResult<String> _error(NetworkFailureType type, [String? message]) =>
    ErrorResult<String>(NetworkFailure(type: type, message: message));

void main() {
  late CircuitBreaker breaker;
  late ResilientExecutor executor;

  setUp(() {
    breaker = CircuitBreaker(failureThreshold: 3);
    executor = ResilientExecutor(circuitBreaker: breaker);
  });

  group('ResilientExecutor', () {
    test('circuit breaker가 open이면 호출 없이 즉시 ErrorResult를 반환한다', () async {
      for (var i = 0; i < 3; i++) {
        breaker.recordFailure();
      }
      var callCount = 0;

      final result = await executor.run<String>(() async {
        callCount++;
        return const Success('ok');
      });

      expect(callCount, 0);
      final failure = result.failureOrNull as NetworkFailure;
      expect(failure.type, NetworkFailureType.server);
      expect(failure.message, contains('불안정'));
    });

    test('첫 시도에서 성공하면 결과를 반환하고 실패 횟수를 초기화한다', () async {
      breaker.recordFailure();
      final result = await executor.run<String>(() async => const Success('data'));

      expect(result.dataOrNull, 'data');
      // 성공으로 초기화되었으므로 2회 더 실패해도 임계값(3) 미만
      breaker.recordFailure();
      breaker.recordFailure();
      expect(breaker.isOpen, isFalse);
    });

    test('타임아웃은 maxRetries까지 재시도한다', () async {
      var callCount = 0;
      final result = await executor.run<String>(
        () async {
          callCount++;
          return _error(NetworkFailureType.timeout);
        },
        maxRetries: 2,
        initialDelay: _delay,
      );

      expect(callCount, 3);
      expect(result, isA<ErrorResult<String>>());
    });

    test('서버 오류는 maxRetries까지 재시도한다', () async {
      var callCount = 0;
      await executor.run<String>(
        () async {
          callCount++;
          return _error(NetworkFailureType.server);
        },
        maxRetries: 2,
        initialDelay: _delay,
      );
      expect(callCount, 3);
    });

    test('404, 401 같은 요청 문제는 재시도하지 않는다', () async {
      for (final type in [
        NetworkFailureType.notFound,
        NetworkFailureType.unauthorized,
        NetworkFailureType.client,
      ]) {
        var callCount = 0;
        await executor.run<String>(
          () async {
            callCount++;
            return _error(type);
          },
          maxRetries: 3,
          initialDelay: _delay,
        );
        expect(callCount, 1, reason: '$type');
      }
    });

    test('메시지에 5나 timeout이 있어도 타입이 notFound면 재시도하지 않는다', () async {
      var callCount = 0;
      await executor.run<String>(
        () async {
          callCount++;
          return _error(NetworkFailureType.notFound, 'timeout 15 items');
        },
        maxRetries: 3,
        initialDelay: _delay,
      );
      expect(callCount, 1);
    });

    test('NetworkFailure가 아닌 에러는 재시도하지 않는다', () async {
      var callCount = 0;
      await executor.run<String>(
        () async {
          callCount++;
          return const ErrorResult<String>(ParsingFailure(message: 'bad json'));
        },
        maxRetries: 3,
        initialDelay: _delay,
      );
      expect(callCount, 1);
    });

    test('4xx/404는 서킷 브레이커를 열지 않는다', () async {
      for (var i = 0; i < 5; i++) {
        await executor.run<String>(
          () async => _error(NetworkFailureType.notFound),
          maxRetries: 0,
        );
      }
      expect(breaker.isOpen, isFalse);
    });

    test('일시적 장애가 임계값만큼 쌓이면 서킷이 열린다', () async {
      await executor.run<String>(
        () async => _error(NetworkFailureType.timeout),
        maxRetries: 2,
        initialDelay: _delay,
      );
      expect(breaker.isOpen, isTrue);
    });

    test('모든 재시도 소진 후 마지막 ErrorResult를 반환한다', () async {
      var callCount = 0;
      final result = await executor.run<String>(
        () async {
          callCount++;
          return _error(NetworkFailureType.timeout, 'attempt $callCount');
        },
        maxRetries: 2,
        initialDelay: _delay,
      );

      expect(callCount, 3);
      expect(result.failureOrNull?.message, 'attempt 3');
    });

    test('지수 백오프가 적용되어 지연 시간이 증가한다', () async {
      final timestamps = <DateTime>[];
      await ResilientExecutor(circuitBreaker: CircuitBreaker(failureThreshold: 10))
          .run<String>(
        () async {
          timestamps.add(DateTime.now());
          return _error(NetworkFailureType.timeout);
        },
        maxRetries: 2,
        initialDelay: const Duration(milliseconds: 50),
        backoffMultiplier: 2.0,
      );

      expect(timestamps.length, 3);
      final firstGap = timestamps[1].difference(timestamps[0]).inMilliseconds;
      final secondGap = timestamps[2].difference(timestamps[1]).inMilliseconds;
      expect(firstGap, greaterThanOrEqualTo(30));
      expect(secondGap, greaterThanOrEqualTo(60));
      expect(secondGap, greaterThan(firstGap));
    });

    test('재시도 중 성공하면 성공 결과를 반환한다', () async {
      var callCount = 0;
      final result = await executor.run<String>(
        () async {
          callCount++;
          if (callCount < 3) return _error(NetworkFailureType.timeout);
          return const Success('recovered');
        },
        maxRetries: 3,
        initialDelay: _delay,
      );

      expect(callCount, 3);
      expect(result.dataOrNull, 'recovered');
      expect(breaker.isOpen, isFalse);
    });

    test('shouldRetry를 주입하면 기본 정책 대신 사용한다', () async {
      var callCount = 0;
      final custom = ResilientExecutor(
        circuitBreaker: CircuitBreaker(failureThreshold: 10),
        shouldRetry: (_) => true,
      );
      await custom.run<String>(
        () async {
          callCount++;
          return _error(NetworkFailureType.notFound);
        },
        maxRetries: 2,
        initialDelay: _delay,
      );
      expect(callCount, 3);
    });
  });
}
