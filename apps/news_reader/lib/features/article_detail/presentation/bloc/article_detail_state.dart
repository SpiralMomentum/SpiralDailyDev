import 'package:equatable/equatable.dart';
import 'package:utils/result/failure.dart' show Failure;

import 'package:apps.news_reader/features/news_feed/domain/entities/article.dart';

enum ArticleDetailStatus { initial, loading, loaded, error }

class ArticleDetailState extends Equatable {
  const ArticleDetailState({
    this.status = ArticleDetailStatus.initial,
    this.article,
    this.errorMessage,
    this.failure,
  });

  final ArticleDetailStatus status;
  final Article? article;
  final String? errorMessage;

  /// 화면에 보여 줄 실패. 상태 비교(props)에는 포함하지 않는다.
  final Failure? failure;

  ArticleDetailState copyWith({
    ArticleDetailStatus? status,
    Article? article,
    String? Function()? errorMessage,
    Failure? Function()? failure,
  }) {
    return ArticleDetailState(
      status: status ?? this.status,
      article: article ?? this.article,
      errorMessage: errorMessage != null ? errorMessage() : this.errorMessage,
      failure: failure != null ? failure() : this.failure,
    );
  }

  @override
  List<Object?> get props => [status, article, errorMessage];
}
