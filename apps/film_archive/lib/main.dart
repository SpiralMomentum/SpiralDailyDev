import 'package:app_bootstrap/app_bootstrap.dart';

import 'app/di/service_locator.dart';
import 'app/film_archive_app.dart';
import 'tmdb_api_key.dart';

final String _tmdbApiKey = tmdbApiKey;

void main() => bootstrapApp(
      setup: () => ServiceLocator.setup(apiKey: _tmdbApiKey),
      appBuilder: () => const FilmArchiveApp(),
    );
