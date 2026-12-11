import 'package:app_bootstrap/app_bootstrap.dart';

import 'package:spiral_trade_show/app/di/service_locator.dart';
import 'package:spiral_trade_show/app/trade_show_app.dart';

void main() => bootstrapApp(
      setup: ServiceLocator.setup,
      appBuilder: () => const TradeShowApp(),
    );
