import 'package:equatable/equatable.dart';
import 'package:utils/result/failure.dart' show Failure;

import 'package:apps.news_reader/features/news_feed/domain/entities/article.dart';

enum SearchStatus { initial, loading, loaded, error }

class SearchState extends Equatable {
  const SearchState({
    this.status = SearchStatus.initial,
    this.articles = const [],
    this.searchHistory = const [],
    this.query = '',
    this.hasMore = false,
    this.cursor,
    this.errorMessage,
    this.failure,
  });

  final SearchStatus status;
  final List<Article> articles;
  final List<String> searchHistory;
  final String query;
  final bool hasMore;
  final String? cursor;
  final String? errorMessage;

  /// 화면에 보여 줄 실패. 상태 비교(props)에는 포함하지 않는다.
  final Failure? failure;

  SearchState copyWith({
    SearchStatus? status,
    List<Article>? articles,
    List<String>? searchHistory,
    String? query,
    bool? hasMore,
    String? Function()? cursor,
    String? Function()? errorMessage,
    Failure? Function()? failure,
  }) {
    return SearchState(
      status: status ?? this.status,
      articles: articles ?? this.articles,
      searchHistory: searchHistory ?? this.searchHistory,
      query: query ?? this.query,
      hasMore: hasMore ?? this.hasMore,
      cursor: cursor != null ? cursor() : this.cursor,
      errorMessage: errorMessage != null ? errorMessage() : this.errorMessage,
      failure: failure != null ? failure() : this.failure,
    );
  }

  @override
  List<Object?> get props => [
        status,
        articles,
        searchHistory,
        query,
        hasMore,
        cursor,
        errorMessage,
      ];
}
