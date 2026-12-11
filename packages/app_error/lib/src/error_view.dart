import 'package:flutter/material.dart';
import 'package:networking/networking.dart' as net;
import 'package:utils/result/failure.dart' as utils;

import 'failure_kind.dart';
import 'failure_messages.dart';

/// [utils.Failure]를 사용자용 아이콘/제목/문구/재시도 버튼으로 보여 주는 뷰.
///
/// 예외 문자열(`failure.message`, `cause`)은 노출하지 않고 [FailureMessages]의
/// 고정 문구만 보여 준다. 유일한 예외는 [utils.BusinessRuleFailure]의 `message`로,
/// 도메인에서 사용자에게 보이도록 작성한 문구이기 때문에 그대로 보여 준다.
///
/// 재시도 버튼은 [onRetry]가 있고 같은 요청을 다시 보내면 달라질 수 있는
/// 실패일 때만 보인다(인증, 권한, 404, 4xx는 숨김).
class ErrorView extends StatelessWidget {
  const ErrorView({
    super.key,
    required this.failure,
    this.onRetry,
    this.compact = false,
    this.messages = FailureMessages.ko,
  });

  final utils.Failure failure;
  final VoidCallback? onRetry;
  final bool compact;
  final FailureMessages messages;

  @override
  Widget build(BuildContext context) {
    final kind = failureKindOf(failure);
    final text = messages.textOf(kind);
    final message = _messageFor(kind, text);
    final retry = net.isManuallyRetryable(failure) ? onRetry : null;

    if (compact) {
      return _CompactErrorView(
        icon: _iconFor(kind),
        message: message,
        onRetry: retry,
        retryLabel: messages.retryLabel,
      );
    }

    final theme = Theme.of(context);
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              _iconFor(kind),
              size: 64,
              color: theme.colorScheme.error.withValues(alpha: 0.6),
            ),
            const SizedBox(height: 16),
            Text(
              text.title,
              style: theme.textTheme.titleMedium,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 8),
            Text(
              message,
              style: theme.textTheme.bodyMedium?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
              ),
              textAlign: TextAlign.center,
            ),
            if (retry != null) ...[
              const SizedBox(height: 24),
              FilledButton.icon(
                onPressed: retry,
                icon: const Icon(Icons.refresh),
                label: Text(messages.retryLabel),
              ),
            ],
          ],
        ),
      ),
    );
  }

  String _messageFor(FailureKind kind, FailureText text) {
    if (kind == FailureKind.businessRule) {
      final domainMessage = failure.message;
      if (domainMessage != null && domainMessage.isNotEmpty) {
        return domainMessage;
      }
    }
    return text.message;
  }

  static IconData _iconFor(FailureKind kind) {
    switch (kind) {
      case FailureKind.noConnection:
      case FailureKind.network:
        return Icons.wifi_off;
      case FailureKind.timeout:
        return Icons.hourglass_bottom;
      case FailureKind.server:
        return Icons.cloud_off;
      case FailureKind.unauthorized:
      case FailureKind.forbidden:
        return Icons.lock_outline;
      case FailureKind.notFound:
        return Icons.search_off;
      case FailureKind.localStorage:
        return Icons.storage;
      case FailureKind.client:
      case FailureKind.serialization:
      case FailureKind.cancelled:
      case FailureKind.parsing:
      case FailureKind.businessRule:
      case FailureKind.unknown:
        return Icons.error_outline;
    }
  }
}

class _CompactErrorView extends StatelessWidget {
  const _CompactErrorView({
    required this.icon,
    required this.message,
    required this.retryLabel,
    this.onRetry,
  });

  final IconData icon;
  final String message;
  final String retryLabel;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      child: Row(
        children: [
          Icon(icon, size: 20, color: theme.colorScheme.error),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              message,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.error,
              ),
            ),
          ),
          if (onRetry != null)
            IconButton(
              icon: const Icon(Icons.refresh, size: 20),
              onPressed: onRetry,
              tooltip: retryLabel,
            ),
        ],
      ),
    );
  }
}
