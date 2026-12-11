import 'package:app_bootstrap/app_bootstrap.dart';
import 'package:app_logging/app_logging.dart';
import 'package:apps.daily_memo/app/app.dart';
import 'package:apps.daily_memo/app/app_bloc_observer.dart';
import 'package:apps.daily_memo/app/di/service_locator.dart';
import 'package:apps.daily_memo/core/firebase/firebase_crash_reporter.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_crashlytics/firebase_crashlytics.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'firebase_options.dart';

void main() {
  Bloc.observer = const AppBlocObserver();

  bootstrapApp(
    setup: () async {
      await Firebase.initializeApp(
        options: DefaultFirebaseOptions.currentPlatform,
      );

      CrashReporter.instance = FirebaseCrashReporter();

      await ServiceLocator.setupLocatorSingleton();
    },
    appBuilder: () => const App(),
    onFlutterError: (details) =>
        FirebaseCrashlytics.instance.recordFlutterFatalError(details),
    onUncaughtError: (error, stack) =>
        FirebaseCrashlytics.instance.recordError(error, stack, fatal: true),
  );
}
