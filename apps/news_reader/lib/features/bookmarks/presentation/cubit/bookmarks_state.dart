import 'package:equatable/equatable.dart';
import 'package:utils/result/failure.dart' show Failure;
import 'package:apps.news_reader/features/bookmarks/domain/entities/bookmark.dart';

enum BookmarksStatus { initial, loading, loaded, error }

class BookmarksState extends Equatable {
  const BookmarksState({
    this.status = BookmarksStatus.initial,
    this.bookmarks = const [],
    this.errorMessage,
    this.failure,
  });

  final BookmarksStatus status;
  final List<Bookmark> bookmarks;
  final String? errorMessage;

  /// 화면에 보여 줄 실패. 상태 비교(props)에는 포함하지 않는다.
  final Failure? failure;

  BookmarksState copyWith({
    BookmarksStatus? status,
    List<Bookmark>? bookmarks,
    String? Function()? errorMessage,
    Failure? Function()? failure,
  }) {
    return BookmarksState(
      status: status ?? this.status,
      bookmarks: bookmarks ?? this.bookmarks,
      errorMessage: errorMessage != null ? errorMessage() : this.errorMessage,
      failure: failure != null ? failure() : this.failure,
    );
  }

  @override
  List<Object?> get props => [status, bookmarks, errorMessage];
}
