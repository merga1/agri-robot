import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:agri_robot_app/core/api_client.dart';
import 'package:agri_robot_app/core/l10n/app_localizations.dart';
import 'package:agri_robot_app/core/network/api_exception.dart';
import 'package:agri_robot_app/core/providers.dart';
import 'package:agri_robot_app/core/push/push_service.dart';
import 'package:agri_robot_app/core/storage/offline_cache.dart';
import 'package:agri_robot_app/core/storage/token_storage.dart';
import 'package:agri_robot_app/core/theme/app_theme.dart';
import 'package:agri_robot_app/features/alerts/alerts_controller.dart';
import 'package:agri_robot_app/features/alerts/models/alert_item.dart';
import 'package:agri_robot_app/features/dashboard/models/device.dart';
import 'package:agri_robot_app/features/dashboard/models/sensor_reading.dart';
import 'package:agri_robot_app/features/settings/help_screen.dart';
import 'package:agri_robot_app/features/settings/settings_screen.dart';

class _MemoryTokenStorage extends TokenStorage {
  String? localeCode;
  String? token = 'tok';

  @override
  Future<String?> readToken() async => token;

  @override
  Future<void> saveLocaleCode(String code) async => localeCode = code;

  @override
  Future<String?> readLocaleCode() async => localeCode;
}

class _FailingApiClient extends ApiClient {
  _FailingApiClient(super.storage);

  bool shouldFail = false;

  @override
  Future<List<Device>> devices() async {
    if (shouldFail) throw const ApiException('No internet connection');
    return const [
      Device(
        id: 1,
        deviceId: 'node-1',
        name: 'North Plot',
        kind: 'soil_node',
        fieldName: 'Field A',
        online: true,
      ),
    ];
  }

  @override
  Future<SensorReading> latest(String deviceId) async {
    if (shouldFail) throw const ApiException('No internet connection');
    return const SensorReading(moisture: 41.5, ph: 6.4, temp: 23.0, battery: 3.9);
  }

  @override
  Future<List<AlertItem>> alerts() async {
    if (shouldFail) throw const ApiException('No internet connection');
    return [
      AlertItem(
        id: 10,
        deviceId: 'node-1',
        message: 'moisture < 25',
        value: 19.2,
        createdAt: DateTime.utc(2026, 12, 20, 8, 30),
        acknowledged: false,
      ),
    ];
  }
}

void main() {
  setUpAll(() {
    GoogleFonts.config.allowRuntimeFetching = false;
  });

  group('OfflineCache', () {
    test('saves, reads, and clears devices, readings, and alerts', () async {
      final cache = OfflineCache(InMemoryCacheStore());
      final now = DateTime.utc(2026, 12, 20, 9, 0);

      await cache.saveDevices(
        const [
          Device(
            id: 1,
            deviceId: 'node-1',
            name: 'Node 1',
            kind: 'soil_node',
            online: true,
          ),
        ],
        now: now,
      );
      await cache.saveLatestReading(
        'node-1',
        const SensorReading(moisture: 38.2, n: 14.0),
        now: now,
      );
      await cache.saveAlerts(
        [
          AlertItem(
            id: 1,
            deviceId: 'node-1',
            message: 'Low moisture',
            value: 18.0,
            createdAt: now,
            acknowledged: false,
          ),
        ],
        now: now,
      );

      final devs = await cache.readDevices();
      expect(devs, isNotNull);
      expect(devs!.data.single.deviceId, 'node-1');

      final reading = await cache.readLatestReading('node-1');
      expect(reading, isNotNull);
      expect(reading!.data.moisture, 38.2);
      expect(reading.data.n, 14.0);

      final alerts = await cache.readAlerts();
      expect(alerts, isNotNull);
      expect(alerts!.data.single.message, 'Low moisture');

      await cache.clearAll();
      expect(await cache.readDevices(), isNull);
      expect(await cache.readLatestReading('node-1'), isNull);
      expect(await cache.readAlerts(), isNull);
    });
  });

  group('Provider offline fallback', () {
    test('devices, latest reading, and alerts fall back to cache on network error', () async {
      final storage = _MemoryTokenStorage();
      final api = _FailingApiClient(storage);
      final cache = OfflineCache(InMemoryCacheStore());

      final container = ProviderContainer(
        overrides: [
          tokenStorageProvider.overrideWithValue(storage),
          apiProvider.overrideWithValue(api),
          offlineCacheProvider.overrideWithValue(cache),
        ],
      );
      addTearDown(container.dispose);

      // Seed cache from a successful fetch
      final initialDevices = await container.read(devicesProvider.future);
      expect(initialDevices.single.name, 'North Plot');

      await container.read(latestProvider('node-1').notifier).refresh();
      expect(container.read(latestProvider('node-1')).value?.moisture, 41.5);

      await container.read(alertsControllerProvider.notifier).refresh();
      expect(container.read(alertsControllerProvider).value?.single.id, 10);

      // Simulate offline network error
      api.shouldFail = true;
      container.invalidate(devicesProvider);
      final cachedDevices = await container.read(devicesProvider.future);
      expect(cachedDevices.single.deviceId, 'node-1');
      expect(container.read(dashboardCachedAtProvider), isNotNull);

      final freshReadingContainer = ProviderContainer(
        overrides: [
          tokenStorageProvider.overrideWithValue(storage),
          apiProvider.overrideWithValue(api),
          offlineCacheProvider.overrideWithValue(cache),
        ],
      );
      addTearDown(freshReadingContainer.dispose);
      await freshReadingContainer.read(latestProvider('node-1').notifier).refresh();
      expect(freshReadingContainer.read(latestProvider('node-1')).value?.moisture, 41.5);

      await freshReadingContainer.read(alertsControllerProvider.notifier).refresh();
      expect(freshReadingContainer.read(alertsControllerProvider).value?.single.id, 10);
    });
  });

  group('Localization, routes, and HelpScreen', () {
    test('PushRouteValidator allows /help and /settings', () {
      expect(PushRouteValidator.isAllowed('/help'), isTrue);
      expect(PushRouteValidator.isAllowed('/settings'), isTrue);
    });

    testWidgets('SettingsScreen switches language to Amharic', (tester) async {
      final storage = _MemoryTokenStorage();
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            tokenStorageProvider.overrideWithValue(storage),
          ],
          child: Consumer(
            builder: (context, ref, _) {
              return MaterialApp(
                theme: lightTheme,
                locale: ref.watch(localeProvider),
                supportedLocales: AppLocalizations.supportedLocales,
                localizationsDelegates: const [
                  AppLocalizations.delegate,
                  GlobalMaterialLocalizations.delegate,
                  GlobalWidgetsLocalizations.delegate,
                  GlobalCupertinoLocalizations.delegate,
                ],
                home: const SettingsScreen(),
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Settings'), findsOneWidget);
      expect(find.text('Help & Guide'), findsOneWidget);

      await tester.tap(find.text('Language'));
      await tester.pumpAndSettle();

      await tester.tap(find.text('አማርኛ (Amharic)'));
      await tester.pumpAndSettle();

      expect(storage.localeCode, 'am');
      expect(find.text('ቅንብሮች'), findsOneWidget);
      expect(find.text('እገዛ እና መመሪያ'), findsOneWidget);
    });

    testWidgets('HelpScreen renders localized guidance in Amharic', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('am'),
          supportedLocales: AppLocalizations.supportedLocales,
          localizationsDelegates: [
            AppLocalizations.delegate,
            GlobalMaterialLocalizations.delegate,
            GlobalWidgetsLocalizations.delegate,
            GlobalCupertinoLocalizations.delegate,
          ],
          home: HelpScreen(),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('እገዛ እና መመሪያ'), findsOneWidget);
      expect(find.text('የአፈር እና ሰብል ወሰኖች'), findsOneWidget);
      expect(find.text('የሮቦት ቁጥጥር እና ደህንነት'), findsOneWidget);
    });
  });
}
