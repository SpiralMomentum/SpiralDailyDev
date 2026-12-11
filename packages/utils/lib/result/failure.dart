abstract class Failure {
  const Failure({
    this.message,
    this.code,
    this.cause,
    this.stackTrace,
  });

  final String? message;
  final String? code;
  final Object? cause;
  final StackTrace? stackTrace;
}

class NetworkFailure extends Failure {
  const NetworkFailure({
    super.message,
    super.code,
    super.cause,
    super.stackTrace,
  });
}

class ParsingFailure extends Failure {
  const ParsingFailure({
    super.message,
    super.code,
    super.cause,
    super.stackTrace,
  });
}

class LocalStorageFailure extends Failure {
  const LocalStorageFailure({
    super.message,
    super.code,
    super.cause,
    super.stackTrace,
  });
}

class BusinessRuleFailure extends Failure {
  const BusinessRuleFailure({
    super.message,
    super.code,
    super.cause,
    super.stackTrace,
  });
}

/// 분류할 수 없는 예상 밖의 실패. 화면에서 실패 정보가 없을 때의 기본값으로도 쓴다.
class UnexpectedFailure extends Failure {
  const UnexpectedFailure({
    super.message,
    super.code,
    super.cause,
    super.stackTrace,
  });
}
