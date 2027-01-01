import 'package:flutter_test/flutter_test.dart';
import 'package:agri_robot_app/core/constants/thresholds.dart';
import 'package:agri_robot_app/features/dashboard/models/sensor_reading.dart';

void main() {
  test('SensorReading parses, merges, serializes, and reads ec and salinity', () {
    final base = SensorReading.fromJson({'moisture': 40, 'ec': 850.5, 'salinity': 420});
    expect(base.ec, 850.5);
    expect(base.salinity, 420.0);
    expect(base.valueFor('ec'), 850.5);
    expect(base.valueFor('salinity'), 420.0);
    final merged = base.mergeFromJson({'ec': 1200});
    expect(merged.ec, 1200.0);
    expect(merged.salinity, 420.0);
    final json = merged.toJson();
    expect(json['ec'], 1200.0);
    expect(json['salinity'], 420.0);
  });

  test('SensorThresholds includes ec and salinity metadata and warning checks', () {
    expect(SensorThresholds.metaFor('ec').unit, 'µS/cm');
    expect(SensorThresholds.metaFor('salinity').unit, 'mg/L');
    expect(SensorThresholds.evaluateStatus('ec', 1000), SensorStatus.normal);
    expect(SensorThresholds.evaluateStatus('ec', 2500), SensorStatus.warning);
    expect(SensorThresholds.evaluateStatus('salinity', 500), SensorStatus.normal);
    expect(SensorThresholds.evaluateStatus('salinity', 1500), SensorStatus.warning);
  });
}
