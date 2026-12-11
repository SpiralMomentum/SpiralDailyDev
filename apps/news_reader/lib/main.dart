import 'package:app_bootstrap/app_bootstrap.dart';
import 'package:apps.news_reader/app/app.dart';
import 'package:apps.news_reader/app/di/service_locator.dart';
import 'package:apps.news_reader/app/route/app_routes.dart';
import 'package:apps.news_reader/features/settings/domain/repositories/settings_repository.dart';
import 'package:utils/result/result.dart';

void main() => bootstrapApp(
      setup: ServiceLocator.setupLocatorSingleton,
      appBuilder: () async {
        final settingsRepo = getIt.get<SettingsRepository>();
        final result = await settingsRepo.isOnboardingCompleted();

        final onboardingDone = switch (result) {
          Success(data: final completed) => completed,
          ErrorResult() => false,
        };

        final initialLocation = onboardingDone
            ? AppRoutes.feed.path
            : AppRoutes.onboarding.path;

        return App(initialLocation: initialLocation);
      },
    );
