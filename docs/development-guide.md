# Agri Robot Development & Deployment Guide

## 1. Local Development
1. Start backend locally (from `backend/`):
   ```powershell
   python -m alembic upgrade head
   python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
2. Run hardware simulator (soil node + fake robot, from `simulator/`):
   ```powershell
   python fake_node.py
   ```
3. Run tests:
   ```powershell
   cd backend && python -m pytest -v
   cd ../simulator && python -m pytest -v
   cd ../mobile_app && flutter analyze --no-pub && flutter test --no-pub
   ```
4. Build Android APK pointing to your backend URL (overridden at runtime via Server URL dialog):
   ```powershell
   cd mobile_app
   flutter build apk --release --dart-define=API_BASE_URL=http://10.0.2.2:8000
   ```

## 2. Manual Setup Needed for Production Push Notifications (Step 6)
1. Create a Firebase project and register the Android app (`com.example.agri_robot_app` or your production package ID).
2. Download `google-services.json` to `mobile_app/android/app/google-services.json` (ignored by `.gitignore`).
3. Run `flutterfire configure` inside `mobile_app/` to replace the stub `lib/firebase_options.dart` and apply the Google Services Gradle plugin.
4. Generate a Firebase service-account JSON key, place it outside Git on the backend host, and set `FCM_CREDENTIALS_FILE` in `infra/.env`.
5. (For iOS later) Run `flutter create --platforms=ios .` on macOS, upload your APNs key to Firebase, and enable Push Notifications + Background Modes in Xcode.

## 3. Release Signing (Android)
1. Generate a release keystore and copy `mobile_app/android/key.properties.example` to `mobile_app/android/key.properties`.
2. `mobile_app/android/app/build.gradle.kts` automatically picks up `key.properties` when present; both `key.properties` and `*.jks`/`*.keystore` are excluded by `.gitignore`.

## 4. Production Infra Checklist
1. Copy `infra/.env.prod.example` to `infra/.env` and replace `JWT_SECRET`, `POSTGRES_PASSWORD`, `INFLUX_TOKEN`, and `DOMAIN_NAME`.
2. Create `infra/mosquitto/passwd` (`mosquitto_passwd -c passwd agri_device`) and place TLS certs under `infra/mosquitto/certs/` (`ca.crt`, `server.crt`, `server.key`).
3. Launch with the production overlay (HTTPS + `wss://` via Caddy, TLS MQTT on `8883`, `AUTO_CREATE_TABLES=false` with Alembic):
   ```bash
   cd infra
   docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
   ```
4. Build the mobile app with HTTPS:
   ```bash
   flutter build apk --release --dart-define=API_BASE_URL=https://api.example.com
   ```
