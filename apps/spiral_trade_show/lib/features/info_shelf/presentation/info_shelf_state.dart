
import 'package:equatable/equatable.dart';
import 'package:utils/utils.dart' show Failure;
import 'package:ui_components/card/info.dart';

enum InfoShelfStatus { initial, loading, success, failure }

extension InfoShelfStatusEX on InfoShelfStatus {
  bool get isInitial => this == InfoShelfStatus.initial;
  bool get isLoading => this == InfoShelfStatus.loading;
  bool get isSuccess => this == InfoShelfStatus.success;
  bool get isFailure => this == InfoShelfStatus.failure;
}

final class InfoShelfState extends Equatable {
  final InfoShelfStatus status;
  final List<Info> info;

  /// 마지막 실패. 화면이 종류별 안내와 재시도 여부를 정하는 데 쓰며, 상태 비교(props)에는 포함하지 않는다.
  final Failure? failure;

  const InfoShelfState({
    this.status = InfoShelfStatus.initial,
    required this.info,
    this.failure,
  });

  InfoShelfState copyWith({
    InfoShelfStatus? status,
    List<Info>? info,
    Failure? Function()? failure,
  }) {
    return InfoShelfState(
      status: status ?? this.status,
      info: info ?? this.info,
      failure: failure != null ? failure() : this.failure,
    );
  }

  @override
  List<Object?> get props => [status, info];
}