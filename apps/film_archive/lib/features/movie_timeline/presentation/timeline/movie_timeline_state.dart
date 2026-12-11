import 'package:film_archive/features/movie_timeline/domain/entities/movie_sort_option.dart';
import 'package:film_archive/features/movie_timeline/domain/entities/movie_summary.dart';
import 'package:utils/utils.dart' show Failure;

class MovieTimelineState {
  const MovieTimelineState({
    required this.timeline,
    required this.isLoading,
    required this.sortOption,
    this.errorMessage,
    this.failure,
    this.inputMessage,
    this.noticeMessage,
  });

  const MovieTimelineState.initial()
      : timeline = const [],
        isLoading = false,
        sortOption = MovieSortOption.popularity,
        errorMessage = null,
        failure = null,
        inputMessage = null,
        noticeMessage = null;

  final List<MovieSummary> timeline;
  final bool isLoading;
  final MovieSortOption sortOption;
  final String? errorMessage;

  /// 화면에 보여 줄 실패. 타입에 따라 안내 문구와 재시도 여부가 달라진다.
  final Failure? failure;
  final String? inputMessage;
  final String? noticeMessage;

  MovieTimelineState copyWith({
    List<MovieSummary>? timeline,
    bool? isLoading,
    MovieSortOption? sortOption,
    String? errorMessage,
    Failure? failure,
    String? inputMessage,
    String? noticeMessage,
  }) {
    return MovieTimelineState(
      timeline: timeline ?? this.timeline,
      isLoading: isLoading ?? this.isLoading,
      sortOption: sortOption ?? this.sortOption,
      errorMessage: errorMessage,
      failure: failure,
      inputMessage: inputMessage,
      noticeMessage: noticeMessage,
    );
  }
}
