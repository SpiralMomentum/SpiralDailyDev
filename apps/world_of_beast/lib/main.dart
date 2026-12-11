import 'package:app_bootstrap/app_bootstrap.dart';

import 'package:world_of_beast/app/di/service_locator.dart';
import 'package:world_of_beast/app/world_of_beasts_app.dart';
export 'package:world_of_beast/app/world_of_beasts_app.dart';

void main() => bootstrapApp(
      setup: ServiceLocator.setup,
      appBuilder: () => const WorldOfBeastsApp(),
    );
