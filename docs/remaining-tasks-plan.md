# Agri Robot Platform — Complete Remaining Tasks, Bug Fixes & Deep Implementation Guide

**Prepared:** 1 January 2027  
**Sources:**  
- Project Status Review (`Agri Robot: Project Status Review`, 1 Jan 2027)  
- Development Instructions (`Agri Robot Mobile App and Backend`, Steps 0–8)  
- Direct codebase & Git inspection (`main`, working tree, and `remotes/origin/task-8-localization-offline-derartu`)

---

## 1. Executive Summary & Current State

The software foundation (**FastAPI backend**, **Flutter mobile app** through Steps 1–7 + local Step 8, **hardware simulator**, and **LoRa-to-MQTT gateway skeleton**) is built and passes automated Python tests (`backend`: 28 passed, `gateway`: 3 passed, `simulator`: 2 passed). However, **the system is not yet connected to real physical sensors, real robot navigation hardware, live production infrastructure, or Firebase Cloud Messaging**.

Additionally, auditing the codebase and the 1 Jan 2027 review revealed **6 concrete software/infra bugs**, **missing sensor metrics (`ec` and `salinity`)**, **stubbed RS485 Modbus probe reads**, **zero on-robot navigation/motor control code**, and an **unmerged remote localization branch (`origin/task-8-localization-offline-derartu`)** that contains **Afaan Oromoo (`om`)** support alongside English and Amharic.

### Component Readiness Matrix

| Layer | Current State | What Still Needs Work |
|---|---|---|
| **Mobile App (`mobile_app/`)** | Steps 1–7 implemented; local Step 8 (`en`/`am`, `OfflineCache`, `HelpScreen`) implemented locally; `en`/`am`/`om` ARB localization exists on `origin/task-8-localization-offline-derartu` | Merge/reconcile Oromo (`om`) localization cleanly; add `ec` & `salinity` tiles/charts/rules; run `flutter test` after merge; configure Firebase (`google-services.json`, `flutterfire configure`) & release keystore |
| **Backend (`backend/`)** | Auth, devices, telemetry (`soil`/`crop` + SQL fallback), alerts + 10m cooldown, robot status/commands/leases, WS live stream, push engine, fields/missions/schedules/operations; Alembic `0006` | Fix 3 missing Alembic indexes; fix InfluxDB buffered timestamp bug; fix drive `int(ts)` quantization; add `ec` & `salinity` columns/bounds/queries |
| **Gateway (`gateway/`)** | `bridge.py`, `protocol.py`, `offline_buffer.py`, `SerialLoRaTransport`, `SpiSx127xTransport`, `agri-gateway.service` | Fix reboot `seq` duplicate-drop bug; fix SPI `0xF3` sync-word bug; fix drive timestamp jitter; add `ec` & `salinity` to JSON + binary frame |
| **Soil Node Firmware (`firmware/`)** | `esp32_soil_node.ino` & `esp32_lora_usb_bridge.ino` templates exist | Implement real 4800 baud RS485 Modbus RTU probe reading; remove fake fallback values (`pH=6.5`, `N=18`, `P=10`, `K=24`, `temp=24°C`, `hum=50%`); move moisture/temp/EC/salinity to real probe; verify field timing |
| **Robot Navigation Hardware** | Only simulated in `simulator/fake_node.py` | **Missing entirely** in Git: write motor control, GPS, obstacle avoidance, 500 ms dead-man failsafe, physical E-stop, and MQTT/LoRa telemetry/command handler |
| **Infra & Production (`infra/`)** | `docker-compose.yml`, `docker-compose.prod.yml`, `mosquitto.prod.conf`, `Caddyfile`, `.env.prod.example` | Mount TLS certs & Firebase service account key into `api` container; generate real passwords/secrets/certs; deploy & verify live `https://` / `wss://` / MQTT `8883` server |

---

## 2. System Timing & Policy Reference

Every component across firmware, gateway, backend, and mobile must agree on these timing thresholds (schedules default to `Africa/Addis_Ababa`, UTC+3):

| Event / Check | Current Code Value | Behavioral Rule |
|---|---|---|
| **Soil telemetry interval** | `60 s` bench (`300 s` field note) | Defined by `REPORT_INTERVAL_MS` in [esp32_soil_node.ino](file:///c:/Users/Merga/Desktop/agri-robot-platform/firmware/esp32_soil_node/esp32_soil_node.ino) |
| **Soil node marked offline** | `900 s` (15 min) | `settings.soil_node_offline_seconds` checked by `check_offline_soil_nodes` in [device_status.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/backend/app/services/device_status.py) |
| **Robot status stale** | `30 s` (`60 s` UI safety guard) | Backend `is_device_online()` rejects commands (`409 Robot is offline`) after `STATUS_TIMEOUT_SECONDS = 30`; Flutter UI also blocks stale status `> 60 s` |
| **Robot offline + push** | `60 s` | `check_offline_robots()` sets `online = False`, broadcasts WS `status`, and sends `robot_events` push notification after `ROBOT_OFFLINE_SECONDS = 60` |
| **Command ACK timeout** | `15 s` | `mark_timed_out_commands()` marks unacknowledged `sent` commands as `timeout` after `15 s` |
| **Schedule poll & skip** | Every `30 s` | Skipped as `server_down` if `> 5 min` (`300 s`) late, `low_battery` if `< 30%`, `manual_control` if lease/manual/paused, `robot_offline`, or `already_running` |
| **Repeat alert cooldown** | `10 min` | `alert_engine.py` suppresses repeated alerts/pushes for the same rule prefix within `COOLDOWN_MINUTES = 10` |
| **Control lease & dead-man** | `5 s` lease / `500 ms` stop | Mobile heartbeats every `2 s`; lease expires in `5 s`; robot firmware **must** stop motors if no `drive` packet arrives for `500 ms` |

---

## 3. Confirmed Bugs to Fix (Before Field Hardware Tests)

### Bug 1: Readings Lost After a Sensor Node Reboots
- **Where:** [gateway/protocol.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/gateway/protocol.py) (`PacketDeduplicator`)
- **Deep Explanation:**  
  `PacketDeduplicator` stores `(device_id, msg_type, seq)` inside an in-memory set and a bounded `deque(maxlen=256)`. On ESP32 startup, `packetSeq` resets to `0` and increments from `1` upward (`1, 2, 3, ...`). After a battery swap, brownout, watchdog reset, or OTA reflash, the node sends `seq = 1..10`, which still exist inside the bridge's `256`-entry deduplication cache. Because `PacketDeduplicator.is_duplicate()` checks only equality on `(device_id, msg_type, seq)` without considering elapsed time or backward sequence jumps, **every packet after a reboot is silently dropped** (`10 of 10` in reproduction) until `seq` surpasses the highest pre-reboot sequence number.
- **How to Fix:**
  1. **Deduplicate only within a short retransmission window (e.g., `10–30 s`)**: store `(device_id, msg_type, seq) -> received_monotonic_ts` instead of an untimed set, and expire entries older than the LoRa retransmit window.
  2. **Detect node reboot / sequence reset**: track the last `seq` per `(device_id, msg_type)`. If `seq == 1` (or `seq < last_seq` by a non-wrap margin after `> 5 s`), invalidate prior cached `seq` entries for that device immediately.
  3. *(Best long-term)* Add an optional `boot_id` / reboot counter in JSON or reserve a flag bit in the binary header so reboots are unambiguously distinguished from RF duplicates.

### Bug 2: LoRa Manual Drive Drops ~70% of Messages Due to Whole-Second Timestamps
- **Where:** [backend/app/routers/ws.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/backend/app/routers/ws.py) (`_process_drive_message`) & [gateway/bridge.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/gateway/bridge.py) (`_on_mqtt_message`)
- **Deep Explanation:**  
  When forwarding `agri/{id}/drive` messages down to LoRa, `ws.py` publishes `ts = int(time.time())`, truncating the timestamp down to the floor whole second. For example, if a drive command is sent at `1735000000.85`, `ws.py` writes `ts = 1735000000`. When `bridge.py` receives it a few milliseconds later (`1735000000.87`), it calculates `age = time.time() - float(pkt_ts) = 0.87 s` and compares against `max_drive_age_seconds = 0.3`. Any packet arriving in the upper `0.7 s` of every second (`~70%` of the time) fails the check and is **silently discarded** before reaching LoRa, causing jerky or unresponsive manual driving.
- **How to Fix:**
  1. Preserve sub-second precision in `ws.py` and `mqtt_service.publish_drive()` (either use float seconds `round(time.time(), 3)` or include `ts_ms = int(time.time() * 1000)`).
  2. Update `bridge.py` to compute age using `ts_ms` (or float `ts`) **with a realistic clock-skew tolerance**, or measure age from **bridge MQTT receipt time** if Pi and backend clocks are not NTP-locked.
  3. Ensure zero-velocity stop frames (`vx == 0 and wz == 0`) are **never dropped** by the staleness filter.

### Bug 3: Raspberry Pi SPI LoRa HAT Option Never Sets Sync Word `0xF3`
- **Where:** [gateway/lora_transport.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/gateway/lora_transport.py) (`SpiSx127xTransport.open`)
- **Deep Explanation:**  
  Both ESP32 sketches ([esp32_soil_node.ino](file:///c:/Users/Merga/Desktop/agri-robot-platform/firmware/esp32_soil_node/esp32_soil_node.ino) and [esp32_lora_usb_bridge.ino](file:///c:/Users/Merga/Desktop/agri-robot-platform/firmware/esp32_lora_usb_bridge/esp32_lora_usb_bridge.ino)) explicitly configure `LoRa.setSyncWord(0xF3)` (`LORA_SYNC_WORD = 0xF3`) to isolate private farm packets from neighboring LoRa traffic. However, `SpiSx127xTransport.open()` writes frequency, FIFO bases, and modem configs `0x1D`/`0x1E`, **omitting register `0x39` (`RegSyncWord`)**. An SX127x chip defaults `RegSyncWord` to `0x12` at reset, so a Raspberry Pi using `LORA_TRANSPORT=spi` will physically reject every node transmission in hardware.
- **How to Fix:**
  1. Define `_REG_SYNC_WORD = 0x39` in `SpiSx127xTransport` and add configurable `lora_sync_word: int = 0xF3` to `GatewayConfig`.
  2. Write `self._write_reg(self._REG_SYNC_WORD, self._sync_word)` inside `SpiSx127xTransport.open()`.
  3. Also configure explicit spreading factor, bandwidth, coding rate, and CRC settings (`0x26` `RegModemConfig3` LowDataRateOptimize/AgcAutoOn) matching the ESP32 `LoRa` library defaults (`SF7`, `125 kHz`, `CR 4/5`, `CRC on`).

### Bug 4: Production MQTT TLS & Firebase Key Mounts Missing in Docker Compose
- **Where:** [infra/docker-compose.prod.yml](file:///c:/Users/Merga/Desktop/agri-robot-platform/infra/docker-compose.prod.yml) & [infra/.env.prod.example](file:///c:/Users/Merga/Desktop/agri-robot-platform/infra/.env.prod.example)
- **Deep Explanation:**  
  In `.env.prod.example`, the `api` container is configured with `MQTT_TLS_CA_CERT=/app/certs/ca.crt` and `FCM_CREDENTIALS_FILE=/app/secrets/fcm-service-account.json`. Yet in `docker-compose.prod.yml`, `./mosquitto/certs` is only mounted into the `mosquitto` service, and **neither `/app/certs` nor `/app/secrets` is mounted into the `api` service**. On startup in production, `mqtt_service.start()` calling `client.tls_set('/app/certs/ca.crt')` will raise `FileNotFoundError` and fail to connect to Mosquitto port `8883`, while `push_service.init_firebase()` will fall back to console logging because `/app/secrets/fcm-service-account.json` does not exist inside the container.
- **How to Fix:**
  1. Add volumes to `services.api` in [infra/docker-compose.prod.yml](file:///c:/Users/Merga/Desktop/agri-robot-platform/infra/docker-compose.prod.yml):
     ```yaml
     api:
       environment:
         AUTO_CREATE_TABLES: "false"
       volumes:
         - ./mosquitto/certs:/app/certs:ro
         - ./secrets:/app/secrets:ro
     ```
  2. Guard `client.tls_set(...)` cleanly with file existence validation and actionable startup error logs.

### Bug 5: Buffered Offline Readings Receive Arrival Timestamps in InfluxDB
- **Where:** [backend/app/services/influx_service.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/backend/app/services/influx_service.py) (`write_soil`, `write_crop`) & [backend/app/services/mqtt_service.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/backend/app/services/mqtt_service.py)
- **Deep Explanation:**  
  When `gateway/offline_buffer.py` replays queued messages after an outage, every MQTT payload carries its original measurement timestamp in `"ts"`. While `_save_telemetry_sample()` (SQL fallback) correctly uses `datetime.utcfromtimestamp(ts_unix)`, `influx_service.write_soil()` and `write_crop()` construct `Point("soil")` / `Point("crop")` **without calling `.time(...)`**. InfluxDB therefore stamps every replayed point with the server's *arrival time*, distorting historical charts (`1h / 24h / 7d / 30d`) and collapsing hours of offline readings onto a single timestamp.
- **How to Fix:**
  1. Pass `ts` (or extract `data.get("ts")`) into `write_soil()` and `write_crop()`.
  2. Call `p.time(datetime.fromtimestamp(int(ts), tz=timezone.utc), WritePrecision.S)` whenever a valid Unix `ts` is present.
  3. Add a unit test with a mocked Influx write API verifying that `Point` carries the historical `ts` rather than `None` / current time.

### Bug 6: Alembic Migrations Are Missing Three Indexes Defined in SQLAlchemy Models
- **Where:** [backend/alembic/versions/0001_initial_schema.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/backend/alembic/versions/0001_initial_schema.py), [0003_push_notifications.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/backend/alembic/versions/0003_push_notifications.py), [0004_fields_missions_schedules_tracking.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/backend/alembic/versions/0004_fields_missions_schedules_tracking.py) vs. [backend/app/models.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/backend/app/models.py)
- **Deep Explanation:**  
  In production (`AUTO_CREATE_TABLES=false`), tables are created solely by Alembic migrations (`alembic upgrade head`). Comparing `models.py` against `0001`–`0006` shows three `index=True` columns whose indexes were never created in Alembic:
  1. `ix_push_tokens_user_id` on `push_tokens(user_id)` (`models.py:69`)
  2. `ix_push_tokens_token` on `push_tokens(token)` (`models.py:70`)
  3. `ix_schedules_mission_id` on `schedules(mission_id)` (`models.py:114`)
- **How to Fix:**
  Create a new migration `backend/alembic/versions/0007_add_missing_indexes.py` (`down_revision = "0006"`) that creates these 3 indexes safely (checking existing indexes first or using `if_not_exists=True` in SQLAlchemy/PostgreSQL where supported so existing SQLite/Postgres databases upgraded from `create_all` don't crash on duplicate index names).

---

## 4. Ordered Remaining Tasks (Deep Implementation Plan)

### Task 1 — Implement Real RS485 Modbus Soil Probe Reading & Remove Fake Values
**Target files:** [firmware/esp32_soil_node/esp32_soil_node.ino](file:///c:/Users/Merga/Desktop/agri-robot-platform/firmware/esp32_soil_node/esp32_soil_node.ino)

**Why this matters:** Right now, the firmware is only semi-real:
- Moisture is read via uncalibrated ADC on `GPIO34` instead of the RS485 soil probe.
- Temperature and humidity come from a `DHT22` (air, not soil) and emit fake `24.0 °C` / `50%` if `isnan()`.
- `readModbusSoilProbe()` hardcodes `pH = 6.5`, `N = 18.0`, `P = 10.0`, `K = 24.0`.

**Wiring reference (MAX485 TTL-to-RS485 converter):**

| MAX485 Pin | Connect To | Notes |
|---|---|---|
| `RO` | ESP32 `GPIO16` (`RX2`) | Use resistor divider (`1kΩ / 2kΩ`) if MAX485 runs on `5 V` |
| `DI` | ESP32 `GPIO17` (`TX2`) | Works directly with `3.3 V` logic |
| `DE` + `RE` | ESP32 `GPIO21` | Tie together: `HIGH` = transmit Modbus query, `LOW` = receive response |
| `A`, `B` | Probe `A (+)`, `B (-)` | Add `120 Ω` termination if long cable run |
| `GND` | Common ground | Shared between ESP32, MAX485, and probe power supply |

**Implementation steps:**
1. Initialize `Serial2.begin(4800, SERIAL_8N1, RS485_RX, RS485_TX)` and `pinMode(RS485_DE_RE, OUTPUT)`.
2. Switch `DE_RE` `HIGH`, send the 8-byte Modbus RTU query (verify register count/order against your probe datasheet; common 7-in-1 probes use `01 03 00 00 00 07 04 08` for Moisture, Temp, EC, pH, N, P, K, or 8+ registers if Salinity is included), flush `Serial2`, then immediately pull `DE_RE` `LOW`.
3. Read response bytes with timeout (`~300 ms`), verify slave ID (`0x01`), function code (`0x03`), byte count, and **Modbus CRC16 (`0xA001` polynomial)**.
4. Scale registers using datasheet multipliers (typically `÷ 10` for moisture/temp/pH, raw or `÷ 10` for EC/salinity/NPK) and read soil temp/moisture directly from the probe rather than DHT22 air temp.
5. **Never emit fake fallback numbers** (`24.0`, `50`, `6.5`, `18`, `10`, `24`): if Modbus or battery read fails, omit the failed keys from the JSON payload (or skip the reading and log an error code) so the app cleanly renders `--` instead of misleading farmers.

---

### Task 2 — Add `ec` and `salinity` Across the Full Stack
**Target files across 6 subsystems:**

1. **Firmware** ([esp32_soil_node.ino](file:///c:/Users/Merga/Desktop/agri-robot-platform/firmware/esp32_soil_node/esp32_soil_node.ino)):
   - Include `"ec"` (electrical conductivity, e.g., `µS/cm` or `mS/cm` — standardize unit cleanly, e.g., `µS/cm` integer/float matching RS485 7-in-1 probes) and `"salinity"` (`mg/L` or `ppm`) in the LoRa JSON payload.
2. **Gateway** ([gateway/protocol.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/gateway/protocol.py)):
   - Add `"ec"` and `"salinity"` aliases and physical bounds to `_FIELD_ALIASES` and `_SOIL_BOUNDS`.
   - Expand `BINARY_SOIL_STRUCT` (`version+type` byte bumped e.g. to `0x12`, or keep `0x11` legacy support alongside `0x12`) to pack `EC` (`H`) and `Salinity` (`H`) cleanly with CRC16.
3. **Backend & Database**:
   - [backend/app/models.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/backend/app/models.py) + new Alembic migration `0008_add_ec_and_salinity.py`: add `ec = Column(Float, nullable=True)` and `salinity = Column(Float, nullable=True)` to `telemetry_samples`.
   - [backend/app/services/mqtt_service.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/backend/app/services/mqtt_service.py): add `"ec"` and `"salinity"` to `_SOIL_BOUNDS` and `_save_telemetry_sample()`.
   - [backend/app/services/influx_service.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/backend/app/services/influx_service.py) & [telemetry.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/backend/app/routers/telemetry.py): include `"ec"` and `"salinity"` in `_METRICS`, `ALLOWED_METRICS`, `write_soil()`, and `latest()`.
   - [docs/mqtt-topics.md](file:///c:/Users/Merga/Desktop/agri-robot-platform/docs/mqtt-topics.md): update the `agri/{device_id}/telemetry/soil` contract.
4. **Simulator** ([simulator/fake_node.py](file:///c:/Users/Merga/Desktop/agri-robot-platform/simulator/fake_node.py)):
   - Add realistic `"ec"` and `"salinity"` generation to `generate_soil_payload()` and test it in `test_simulator.py`.
5. **Flutter Mobile App**:
   - [sensor_reading.dart](file:///c:/Users/Merga/Desktop/agri-robot-platform/mobile_app/lib/features/dashboard/models/sensor_reading.dart): add `ec` and `salinity` fields (`fromJson`, `mergeFromJson`, `toJson`, `valueFor`).
   - [thresholds.dart](file:///c:/Users/Merga/Desktop/agri-robot-platform/mobile_app/lib/core/constants/thresholds.dart): define warning/critical thresholds & units for `ec` and `salinity`.
   - [dashboard_screen.dart](file:///c:/Users/Merga/Desktop/agri-robot-platform/mobile_app/lib/features/dashboard/dashboard_screen.dart) & [device_detail_screen.dart](file:///c:/Users/Merga/Desktop/agri-robot-platform/mobile_app/lib/features/dashboard/device_detail_screen.dart): add EC & Salinity tiles to `_SensorGrid` and chips/charts to `DeviceDetailScreen`.
   - [alert_rule_editor.dart](file:///c:/Users/Merga/Desktop/agri-robot-platform/mobile_app/lib/features/alerts/alert_rule_editor.dart): support creating alert rules for `ec` and `salinity` with sensible numeric bounds.
   - Localization (`app_en.arb`, `app_am.arb`, `app_om.arb` / `app_localizations.dart`): translate EC & Salinity labels across English, Amharic, and Oromo.

---

### Task 3 — Fix All 6 Confirmed Bugs
Resolve Bugs 1–6 described in Section 3 above (`gateway/protocol.py`, `gateway/bridge.py`, `gateway/lora_transport.py`, `backend/app/routers/ws.py`, `backend/app/services/influx_service.py`, `infra/docker-compose.prod.yml`, `backend/alembic/versions/0007_add_missing_indexes.py`), and add regression tests for each fix (`pytest` for reboot seq reset, sub-second drive timestamp acceptance, `0xF3` sync word config, Influx historical `.time()`, and index creation).

---

### Task 4 — Implement Robot Navigation, Motor Safety & On-Robot Controller
**Why this matters:** Neither `main` nor `origin/task-8-localization-offline-derartu` contains any ROS, motor control, GPS, obstacle avoidance, or on-robot MQTT/LoRa client code. Currently, only `simulator/fake_node.py` answers `goto`, `run_mission`, and `drive` commands.

**Required robot subsystems (on Raspberry Pi + Motor Microcontroller):**
1. **Transport & Command Handler (Pi or ESP32):**
   - Connect to Mosquitto (over Wi-Fi) or LoRa (`ROBOT_LINK=lora`) and subscribe to `agri/{robot_id}/cmd` and `agri/{robot_id}/drive`.
   - Publish `agri/{robot_id}/cmd/ack` (`accepted` immediately, then `done` or `failed`).
   - Support all app actions: `start`, `stop`, `pause`, `resume`, `return_to_base`, `goto {lat, lon}`, `run_mission {mission_id, waypoints}`, `set_mode {mode}`, and QoS 2 `emergency_stop`.
2. **Manual Drive & 500 ms Dead-Man Failsafe (SAFETY CRITICAL):**
   - Receive `{"vx", "wz", "seq", "ts"}` only when `mode == "manual"`.
   - Compute left/right differential wheel speeds `(v_left, v_right)` bounded by physical max speed.
   - Implement a **hardware/firmware watchdog timer (500 ms)**: if no valid drive frame arrives within `500 ms` (e.g., Wi-Fi/LoRa drop, app crash, or lease expiry), motor PWM **must immediately drop to zero (`0, 0`)**.
   - Wire a **physical Emergency Stop switch** in series with motor power (plus software E-stop handler on `emergency_stop`).
3. **GPS, Waypoint Navigation & Obstacle Avoidance:**
   - Read live GPS coordinates (`lat`, `lon`), heading/IMU, and battery percentage (`0–100%`) and publish `agri/{robot_id}/status` every `1–2 s` (must stay under the backend `30 s` stale limit and `60 s` offline threshold) with `"modules": ["monitor"]` (or installed modules) and `"manual_drive": true`.
   - Implement waypoint-following controller (`goto` / `run_mission` / `return_to_base`) with ultrasonic/LiDAR obstacle pause/stop recovery.
   - Emit `agri/{robot_id}/operation` logs (`type: "monitor"`, `lat`, `lon`, `ts`, `details: {"readings_count": ...}`) when field scans complete.

---

### Task 5 — Reconcile & Merge Localization Branch (`origin/task-8-localization-offline-derartu`)
**Why care is required:**  
`git merge-base` shows `remotes/origin/task-8-localization-offline-derartu` branched from initial commit `9dc46b7` and therefore **does not have** backend features added later on `main` (`fields.py`, `missions.py`, `schedules.py`, `operations.py`, `lease_service.py`, `gateway/`, `firmware/`, migrations `0003`–`0006`). Meanwhile, it *does* contain richer Task 8 Flutter features not present in our local `main` Task 8 implementation:
- **Afaan Oromoo (`om`) ARB translations** (`app_om.arb`, `app_localizations_om.dart`) + `OromoMaterialLocalizationsDelegate` (`oromo_material_localizations.dart`) alongside `en` and `am` via `flutter gen-l10n` (`l10n.yaml`).
- Dedicated `LanguageScreen` (`/settings/language`), `OfflineStatusBanner`, and `HelpCenterScreen` + unit/widget tests (`localization_test.dart`, `offline_cache_test.dart`, `help_center_screen_test.dart`).

**Safe merge plan:**
1. **Do NOT overwrite `main`'s backend, `gateway/`, `firmware/`, or `docs/`** with files from `task-8-localization-offline-derartu`.
2. Port `task-8-localization-offline-derartu`'s `mobile_app/lib/l10n/`, `OromoMaterialLocalizationsDelegate`, `LanguageScreen`, `OfflineStatusBanner`, `HelpCenterScreen`, and Task 8 tests cleanly onto `main` (reconciling with `main`'s existing `/alerts`, `/map`, `/schedules`, `/robot`, `/operations`, `/fields`, `/missions` routes and `TokenStorage`/`OfflineCache`).
3. Keep all `main` tests green (`flutter analyze` + full `flutter test`, targeting all 57+ tests plus Oromo localization tests).

---

### Task 6 — Production Deployment, Security Hardening, Firebase Setup & Release APK
Complete every remaining pre-field security and deployment step:

1. **Firebase Setup (Manual Credentials + Gradle Plugin):**
   - Download `google-services.json` from Firebase Console into `mobile_app/android/app/` (git-ignored).
   - Run `flutterfire configure` in `mobile_app/` to replace the stub [firebase_options.dart](file:///c:/Users/Merga/Desktop/agri-robot-platform/mobile_app/lib/firebase_options.dart) and enable `com.google.gms.google-services` in Gradle.
   - Generate Firebase service-account JSON key → save at `infra/secrets/fcm-service-account.json` (git-ignored) and verify `FCM_CREDENTIALS_FILE=/app/secrets/fcm-service-account.json`.
   - *(If supporting iOS)* Generate `mobile_app/ios/` (`flutter create --platforms=ios .`), add `NSLocationWhenInUseUsageDescription`, upload APNs key in Firebase, and enable Push Notifications + Background Modes in Xcode.
2. **Production Secrets, Mosquitto TLS & HTTPS/WSS Server:**
   - Copy [infra/.env.prod.example](file:///c:/Users/Merga/Desktop/agri-robot-platform/infra/.env.prod.example) → `infra/.env` with strong random `JWT_SECRET`, `POSTGRES_PASSWORD`, `INFLUX_TOKEN`, `MQTT_PASSWORD`, and real `DOMAIN_NAME`.
   - Create `infra/mosquitto/passwd` via `mosquitto_passwd -c` and generate/install TLS certificates in `infra/mosquitto/certs/` (`ca.crt`, `server.crt`, `server.key`) for port `8883` (`allow_anonymous false`).
   - Fix Bug 4 mounts in [infra/docker-compose.prod.yml](file:///c:/Users/Merga/Desktop/agri-robot-platform/infra/docker-compose.prod.yml) and bring up Postgres, InfluxDB, Mosquitto, API (`AUTO_CREATE_TABLES=false`, running Alembic), and Caddy (`https://` + `wss://`).
   - Confirm mobile app points to the live HTTPS URL (never ship `dev-secret` or HTTP cleartext in production).
3. **Android Release Signing & APK Build:**
   - Generate release keystore, copy [key.properties.example](file:///c:/Users/Merga/Desktop/agri-robot-platform/mobile_app/android/key.properties.example) → `mobile_app/android/key.properties`.
   - Build signed release APK:
     ```bash
     cd mobile_app
     flutter analyze && flutter test
     flutter build apk --release --dart-define=API_BASE_URL=https://<your-domain>
     ```

---

### Task 7 — End-to-End Hardware & Field Verification Checklist
Run before live farm deployment:

- [ ] **RS485 Sensor Accuracy:** Compare ESP32 soil moisture, pH, EC, salinity, N/P/K, temperature, and battery against multimeter & Phase 1 soil test kit.
- [ ] **LoRa Link & Reboot Resilience:** Power-cycle a soil node after 5 packets; confirm packets `1..10` post-reboot arrive in Mosquitto and FastAPI (Bug 1 check).
- [ ] **SPI / USB Gateway Verification:** Verify Raspberry Pi `bridge.py` (`journalctl -u agri-gateway -f`) decodes packets cleanly over USB serial (and SPI with `0xF3` if used).
- [ ] **Offline Buffering & InfluxDB Timestamps:** Disconnect Pi Wi-Fi for 5 minutes, collect 5 LoRa packets, reconnect Wi-Fi, and verify all 5 points appear in InfluxDB / Flutter `1h` chart at their **original sample timestamps** (Bug 5 check).
- [ ] **App Live WebSocket & Alerts:** Verify `Live` green dot, tiles flash soft blue on real LoRa reading, and crossing threshold fires 1 alert + FCM push notification (with phone screen locked/app closed) respecting the 10-minute cooldown.
- [ ] **Multilingual & Offline App UX:** Switch English ↔ Amharic ↔ Afaan Oromoo (`om`), open Help Center, enable airplane mode on phone, and verify cached readings + offline map tiles remain visible.
- [ ] **Robot Control & Safety (Bench with Wheels Elevated):** Test `start`, `pause`, `resume`, `goto`, `run_mission`, manual drive (`>= 70%` packets delivered after Bug 2 fix), **cut Wi-Fi/LoRa during drive and verify wheels stop within 500 ms**, and test both physical E-stop and 1-second hold Emergency Stop in the app.

---

## 5. Items Needed From You Next

1. **RS485 Soil Probe Datasheet / Model Number:** Exact register map, function code, baud rate (`4800 8N1`?), and scaling factors for moisture, temperature, pH, N, P, K, **EC**, and **salinity**.
2. **Existing Robot Navigation Files (if any):** Any ROS packages, Python/C++ motor controller scripts, or GPS/IMU scripts currently on your Raspberry Pi or robot MCU.
3. **Production Host & Firebase Files:** Your server domain/IP for HTTPS (`Caddyfile`), Firebase `google-services.json`, and backend service-account JSON.
