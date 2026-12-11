import 'package:app_bootstrap/app_bootstrap.dart';

import 'package:adage_spark/app/adage_spark_app.dart';
import 'package:adage_spark/app/di/service_locator.dart';

void main() => bootstrapApp(
      setup: ServiceLocator.setup,
      appBuilder: () => const AdageSparkApp(),
    );
