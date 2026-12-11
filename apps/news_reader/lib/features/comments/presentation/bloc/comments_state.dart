import 'package:equatable/equatable.dart';
import 'package:utils/result/failure.dart' show Failure;

import '../../domain/entities/comment.dart';

enum CommentsStatus { initial, loading, loaded, error }

class CommentsState extends Equatable {
  const CommentsState({
    this.status = CommentsStatus.initial,
    this.comments = const [],
    this.errorMessage,
    this.failure,
  });

  final CommentsStatus status;
  final List<Comment> comments;
  final String? errorMessage;

  /// 화면에 보여 줄 실패. 상태 비교(props)에는 포함하지 않는다.
  final Failure? failure;

  CommentsState copyWith({
    CommentsStatus? status,
    List<Comment>? comments,
    String? Function()? errorMessage,
    Failure? Function()? failure,
  }) {
    return CommentsState(
      status: status ?? this.status,
      comments: comments ?? this.comments,
      errorMessage:
          errorMessage != null ? errorMessage() : this.errorMessage,
      failure: failure != null ? failure() : this.failure,
    );
  }

  @override
  List<Object?> get props => [status, comments, errorMessage];
}
