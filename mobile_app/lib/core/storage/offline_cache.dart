import 'dart:convert';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import '../../features/alerts/models/alert_item.dart';
import '../../features/dashboard/models/device.dart';
import '../../features/dashboard/models/sensor_reading.dart';

abstract class CacheStore {
  Future<String?> read(String key);
  Future<void> write(String key, String value);
  Future<void> delete(String key);
}

class SecureCacheStore implements CacheStore {
  const SecureCacheStore([this._storage = const FlutterSecureStorage()]);

  final FlutterSecureStorage _storage;

  @override
  Future<String?> read(String key) async {
    try {
      return await _storage.read(key: key);
    } catch (_) {
      return null;
    }
  }

  @override
  Future<void> write(String key, String value) async {
    try {
      await _storage.write(key: key, value: value);
    } catch (_) {}
  }

  @override
  Future<void> delete(String key) async {
    try {
      await _storage.delete(key: key);
    } catch (_) {}
  }
}

class InMemoryCacheStore implements CacheStore {
  final Map<String, String> _values = {};

  @override
  Future<String?> read(String key) async => _values[key];

  @override
  Future<void> write(String key, String value) async {
    _values[key] = value;
  }

  @override
  Future<void> delete(String key) async {
    _values.remove(key);
  }
}

class CachedSnapshot<T> {
  const CachedSnapshot({
    required this.data,
    required this.savedAt,
  });

  final T data;
  final DateTime savedAt;
}

class OfflineCache {
  OfflineCache([CacheStore? store]) : _store = store ?? const SecureCacheStore();

  static const _devicesKey = 'cache_devices_v1';
  static const _alertsKey = 'cache_alerts_v1';
  static const _readingPrefix = 'cache_reading_v1_';
  static const _readingIndexKey = 'cache_reading_keys_v1';

  final CacheStore _store;

  Future<void> saveDevices(List<Device> devices, {DateTime? now}) async {
    final savedAt = (now ?? DateTime.now()).toUtc().toIso8601String();
    final payload = jsonEncode({
      'saved_at': savedAt,
      'items': devices.map((d) => d.toJson()).toList(),
    });
    await _store.write(_devicesKey, payload);
  }

  Future<CachedSnapshot<List<Device>>?> readDevices() async {
    final raw = await _store.read(_devicesKey);
    if (raw == null || raw.isEmpty) return null;
    try {
      final decoded = jsonDecode(raw) as Map<String, dynamic>;
      final savedAt = DateTime.parse(decoded['saved_at'] as String).toLocal();
      final list = (decoded['items'] as List<dynamic>)
          .whereType<Map<String, dynamic>>()
          .map(Device.fromJson)
          .toList();
      return CachedSnapshot(data: list, savedAt: savedAt);
    } catch (_) {
      return null;
    }
  }

  Future<void> saveLatestReading(
    String deviceId,
    SensorReading reading, {
    DateTime? now,
  }) async {
    final savedAt = (now ?? DateTime.now()).toUtc().toIso8601String();
    final payload = jsonEncode({
      'saved_at': savedAt,
      'data': reading.toJson(),
    });
    await _store.write('$_readingPrefix$deviceId', payload);
    await _rememberReadingDevice(deviceId);
  }

  Future<CachedSnapshot<SensorReading>?> readLatestReading(String deviceId) async {
    final raw = await _store.read('$_readingPrefix$deviceId');
    if (raw == null || raw.isEmpty) return null;
    try {
      final decoded = jsonDecode(raw) as Map<String, dynamic>;
      final savedAt = DateTime.parse(decoded['saved_at'] as String).toLocal();
      final data = decoded['data'] as Map<String, dynamic>;
      return CachedSnapshot(data: SensorReading.fromJson(data), savedAt: savedAt);
    } catch (_) {
      return null;
    }
  }

  Future<void> saveAlerts(List<AlertItem> alerts, {DateTime? now}) async {
    final savedAt = (now ?? DateTime.now()).toUtc().toIso8601String();
    final trimmed = alerts.take(100).map((a) => a.toJson()).toList();
    final payload = jsonEncode({
      'saved_at': savedAt,
      'items': trimmed,
    });
    await _store.write(_alertsKey, payload);
  }

  Future<CachedSnapshot<List<AlertItem>>?> readAlerts() async {
    final raw = await _store.read(_alertsKey);
    if (raw == null || raw.isEmpty) return null;
    try {
      final decoded = jsonDecode(raw) as Map<String, dynamic>;
      final savedAt = DateTime.parse(decoded['saved_at'] as String).toLocal();
      final list = (decoded['items'] as List<dynamic>)
          .whereType<Map<String, dynamic>>()
          .map(AlertItem.fromJson)
          .toList();
      return CachedSnapshot(data: list, savedAt: savedAt);
    } catch (_) {
      return null;
    }
  }

  Future<void> _rememberReadingDevice(String deviceId) async {
    final existing = await _readReadingIndex();
    if (existing.contains(deviceId)) return;
    existing.add(deviceId);
    await _store.write(_readingIndexKey, jsonEncode(existing));
  }

  Future<List<String>> _readReadingIndex() async {
    final raw = await _store.read(_readingIndexKey);
    if (raw == null || raw.isEmpty) return <String>[];
    try {
      final list = jsonDecode(raw);
      if (list is List) {
        return list.map((e) => e.toString()).toList();
      }
    } catch (_) {}
    return <String>[];
  }

  Future<void> clearAll() async {
    final ids = await _readReadingIndex();
    for (final id in ids) {
      await _store.delete('$_readingPrefix$id');
    }
    await _store.delete(_readingIndexKey);
    await _store.delete(_devicesKey);
    await _store.delete(_alertsKey);
  }
}
