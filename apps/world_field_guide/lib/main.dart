import 'package:app_bootstrap/app_bootstrap.dart';

import 'package:world_field_guide/app/di/service_locator.dart';
import 'package:world_field_guide/app/world_field_guide_app.dart';

void main() => bootstrapApp(
      setup: () {
        ServiceLocator.setup();
      },
      appBuilder: () => const WorldFieldGuideApp(),
    );
