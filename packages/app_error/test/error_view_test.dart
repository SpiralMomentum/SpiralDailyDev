import 'package:app_error/app_error.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:networking/networking.dart' as net;
import 'package:utils/result/failure.dart' as utils;

void main() {
  Widget buildWidget(Widget child) {
    return MaterialApp(home: Scaffold(body: child));
  }

  group('ErrorView', () {
    testWidgets('연결 불가는 wifi_off 아이콘과 안내 문구를 보여 준다', (tester) async {
      const failure = net.NetworkFailure(type: net.NetworkFailureType.noConnection);

      await tester.pumpWidget(buildWidget(const ErrorView(failure: failure)));

      expect(find.byIcon(Icons.wifi_off), findsOneWidget);
      expect(find.text('연결 없음'), findsOneWidget);
      expect(find.text('인터넷 연결을 확인한 뒤 다시 시도해 주세요.'), findsOneWidget);
    });

    testWidgets('서버 오류와 타임아웃은 서로 다른 문구를 보여 준다', (tester) async {
      await tester.pumpWidget(buildWidget(const ErrorView(
        failure: net.NetworkFailure(type: net.NetworkFailureType.server),
      )));
      expect(find.text('서버 오류'), findsOneWidget);

      await tester.pumpWidget(buildWidget(const ErrorView(
        failure: net.NetworkFailure(type: net.NetworkFailureType.timeout),
      )));
      expect(find.text('응답 지연'), findsOneWidget);
    });

    testWidgets('예외 문자열은 화면에 노출하지 않는다', (tester) async {
      const raw = "DioException [connection error]: SocketException: 5 retries";
      await tester.pumpWidget(buildWidget(const ErrorView(
        failure: utils.NetworkFailure(message: raw),
      )));

      expect(find.textContaining('DioException'), findsNothing);
      expect(find.text('네트워크 오류'), findsOneWidget);
    });

    testWidgets('로컬 저장소 오류는 storage 아이콘을 보여 준다', (tester) async {
      await tester.pumpWidget(buildWidget(const ErrorView(
        failure: utils.LocalStorageFailure(message: 'DB error'),
      )));

      expect(find.byIcon(Icons.storage), findsOneWidget);
      expect(find.text('저장소 오류'), findsOneWidget);
      expect(find.text('DB error'), findsNothing);
    });

    testWidgets('BusinessRuleFailure는 도메인 메시지를 그대로 보여 준다', (tester) async {
      await tester.pumpWidget(buildWidget(const ErrorView(
        failure: utils.BusinessRuleFailure(message: '저장 공간이 부족합니다.'),
      )));

      expect(find.text('저장 공간이 부족합니다.'), findsOneWidget);
    });

    testWidgets('onRetry가 있으면 재시도 버튼을 보여 주고 탭하면 호출한다', (tester) async {
      var retried = false;
      await tester.pumpWidget(buildWidget(ErrorView(
        failure: const net.NetworkFailure(type: net.NetworkFailureType.timeout),
        onRetry: () => retried = true,
      )));

      expect(find.text('재시도'), findsOneWidget);
      await tester.tap(find.text('재시도'));
      expect(retried, isTrue);
    });

    testWidgets('onRetry가 없으면 재시도 버튼을 숨긴다', (tester) async {
      await tester.pumpWidget(buildWidget(const ErrorView(
        failure: net.NetworkFailure(type: net.NetworkFailureType.timeout),
      )));

      expect(find.text('재시도'), findsNothing);
    });

    testWidgets('404와 권한 오류는 onRetry가 있어도 재시도 버튼을 숨긴다', (tester) async {
      for (final type in [
        net.NetworkFailureType.notFound,
        net.NetworkFailureType.unauthorized,
        net.NetworkFailureType.forbidden,
      ]) {
        await tester.pumpWidget(buildWidget(ErrorView(
          failure: net.NetworkFailure(type: type),
          onRetry: () {},
        )));
        expect(find.text('재시도'), findsNothing, reason: '$type');
      }
    });

    testWidgets('compact 모드는 한 줄 레이아웃과 새로고침 버튼을 보여 준다', (tester) async {
      await tester.pumpWidget(buildWidget(ErrorView(
        failure: const net.NetworkFailure(type: net.NetworkFailureType.noConnection),
        compact: true,
        onRetry: () {},
      )));

      expect(find.byIcon(Icons.wifi_off), findsOneWidget);
      expect(find.byIcon(Icons.refresh), findsOneWidget);
    });

    testWidgets('영어 문구를 주입할 수 있다', (tester) async {
      await tester.pumpWidget(buildWidget(ErrorView(
        failure: const net.NetworkFailure(type: net.NetworkFailureType.timeout),
        onRetry: () {},
        messages: FailureMessages.en,
      )));

      expect(find.text('Slow response'), findsOneWidget);
      expect(find.text('Retry'), findsOneWidget);
    });
  });

  group('EmptyView', () {
    testWidgets('아이콘과 문구를 보여 준다', (tester) async {
      await tester.pumpWidget(buildWidget(
        const EmptyView(
          icon: Icons.bookmark_border,
          message: '저장한 기사가 없습니다.',
        ),
      ));

      expect(find.byIcon(Icons.bookmark_border), findsOneWidget);
      expect(find.text('저장한 기사가 없습니다.'), findsOneWidget);
    });

    testWidgets('action 위젯을 보여 준다', (tester) async {
      await tester.pumpWidget(buildWidget(
        EmptyView(
          icon: Icons.search,
          message: '검색 결과가 없습니다.',
          action: ElevatedButton(
            onPressed: () {},
            child: const Text('다시 검색'),
          ),
        ),
      ));

      expect(find.text('다시 검색'), findsOneWidget);
    });
  });
}
