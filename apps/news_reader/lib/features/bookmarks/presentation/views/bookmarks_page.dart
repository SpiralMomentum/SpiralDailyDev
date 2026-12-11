import 'package:flutter/material.dart';
import 'package:app_error/app_error.dart';
import 'package:utils/result/failure.dart' show UnexpectedFailure;
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import 'package:apps.news_reader/features/bookmarks/domain/entities/bookmark.dart';
import '../cubit/bookmarks_cubit.dart';
import '../cubit/bookmarks_state.dart';

class BookmarksPage extends StatelessWidget {
  const BookmarksPage({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Bookmarks')),
      body: BlocBuilder<BookmarksCubit, BookmarksState>(
        builder: (context, state) {
          switch (state.status) {
            case BookmarksStatus.initial:
            case BookmarksStatus.loading:
              return const Center(child: CircularProgressIndicator());
            case BookmarksStatus.error:
              return ErrorView(
                failure: state.failure ?? const UnexpectedFailure(),
                onRetry: () => context.read<BookmarksCubit>().loadBookmarks(),
              );
            case BookmarksStatus.loaded:
              if (state.bookmarks.isEmpty) {
                return Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(
                        Icons.bookmark_outline,
                        size: 64,
                        color: Theme.of(context).colorScheme.outline,
                      ),
                      const SizedBox(height: 16),
                      Text(
                        'No bookmarks yet',
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                    ],
                  ),
                );
              }
              return ListView.builder(
                key: const PageStorageKey('bookmarks_list'),
                itemCount: state.bookmarks.length,
                padding: const EdgeInsets.all(16),
                itemBuilder: (context, index) {
                  return _BookmarkCard(bookmark: state.bookmarks[index]);
                },
              );
          }
        },
      ),
    );
  }
}

class _BookmarkCard extends StatelessWidget {
  const _BookmarkCard({required this.bookmark});
  final Bookmark bookmark;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    return Semantics(
      label: '북마크된 기사: ${bookmark.title}',
      child: Card(
        margin: const EdgeInsets.only(bottom: 12),
        child: InkWell(
          onTap: () => context.push('/article/${bookmark.articleId}'),
          borderRadius: BorderRadius.circular(12),
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Chip(
                        label: Text(
                          bookmark.category,
                          style: theme.textTheme.labelSmall,
                        ),
                        visualDensity: VisualDensity.compact,
                        padding: EdgeInsets.zero,
                      ),
                      const SizedBox(height: 4),
                      Text(
                        bookmark.title,
                        style: theme.textTheme.titleSmall?.copyWith(
                          fontWeight: FontWeight.w600,
                        ),
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                      ),
                      const SizedBox(height: 4),
                      Text(
                        bookmark.summary,
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ],
                  ),
                ),
                IconButton(
                  icon: const Icon(Icons.bookmark_remove),
                  tooltip: '북마크 제거',
                  onPressed: () {
                    context.read<BookmarksCubit>().removeBookmark(bookmark);
                  },
                  iconSize: 20,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
