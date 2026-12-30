# Agri Robot API Specification (`/api/v1` and `/ws/live`)

Base path for REST endpoints: `/api/v1` (Bearer JWT required except `/health`, `/auth/register`, and `/auth/login`).

## Health
- `GET /health` -> `{"status": "ok"}`

## Auth
- `POST /api/v1/auth/register` JSON `{name, email, password}` -> `{access_token, token_type}`
- `POST /api/v1/auth/login` form-urlencoded `{username (=email), password}` -> `{access_token, token_type}`

## Devices, Status & Control Leases
- `GET /api/v1/devices` -> list of user-owned devices
- `POST /api/v1/devices` `{device_id, name, kind, field_name?}` -> device
- `PUT /api/v1/devices/{device_id}` `{name?, field_name?, base_lat?, base_lon?}` -> updated device
- `GET /api/v1/devices/{device_id}/status` -> `{device_id, online, last_seen, mode, battery, lat, lon, current_task, status_updated_at, manual_drive, base_lat, base_lon}`
- `GET /api/v1/devices/{device_id}/capabilities` -> `{modules, active, manual_drive}`
- `GET /api/v1/devices/{device_id}/track?range=24h` (`1h|24h|7d|30d`) -> `[{lat, lon, ts}]`
- `POST /api/v1/devices/{device_id}/control/acquire` -> `{lease_id, expires_at}` or `423 {holder_name}`
- `POST /api/v1/devices/{device_id}/control/heartbeat` `{lease_id}` -> `{expires_at}`
- `POST /api/v1/devices/{device_id}/control/release` `{lease_id}` -> `{ok: true}`

## Telemetry
- `GET /api/v1/telemetry/{device_id}/latest` -> `{moisture, ph, temp, humidity, n, p, k, battery}`
- `GET /api/v1/telemetry/{device_id}?metric=moisture&range=24h` -> `[{t, v}]`

## Commands
- `POST /api/v1/commands/{device_id}` `{action, params}` (`start|stop|pause|resume|return_to_base|goto|set_mode|run_mission|emergency_stop|move`) -> `{cmd_id, device_id, action, status, created_at}`
- `GET /api/v1/commands/{device_id}` -> last 50 commands
- `GET /api/v1/commands/status/{cmd_id}` -> command status (`sent|accepted|done|failed|timeout`)

## Alerts, Rules & Push Notifications
- `GET /api/v1/alerts` -> list of user alerts (newest first)
- `GET /api/v1/alerts/unread-count` -> `{count}`
- `POST /api/v1/alerts/{alert_id}/ack` -> `{ok: true}`
- `GET /api/v1/alert-rules` -> list of rules
- `POST /api/v1/alert-rules` `{device_id, metric, operator ("<"|">"), threshold}` -> rule
- `PATCH /api/v1/alert-rules/{rule_id}` `{enabled?, threshold?}` -> updated rule
- `DELETE /api/v1/alert-rules/{rule_id}` -> `{ok: true}`
- `POST /api/v1/push-tokens` `{token, platform ("android"|"ios"), device_label?}` -> `{ok: true}`
- `DELETE /api/v1/push-tokens` `{token}` -> `{ok: true}`
- `POST /api/v1/push-tokens/test` -> `{ok: true}`
- `GET /api/v1/notification-settings` / `PUT /api/v1/notification-settings`

## Fields, Missions, Schedules & Operations
- `GET|POST /api/v1/fields`, `PUT|DELETE /api/v1/fields/{id}`
- `GET|POST /api/v1/missions`, `PUT|DELETE /api/v1/missions/{id}`
- `GET|POST /api/v1/schedules`, `PATCH|DELETE /api/v1/schedules/{id}`
- `GET /api/v1/schedules/{id}/runs`
- `GET /api/v1/operations?device_id=&type=&from=&to=&limit=&cursor=`
- `GET /api/v1/operations/summary?device_id=&from=&to=`

## Live WebSocket
- `WS /ws/live?token=<JWT>` (closes with `4401` on invalid token; 25s `ping`/`pong`; 3 connections per user max)
  - Server events: `telemetry`, `status`, `alert`, `command_update`, `operation`, `ping`, `drive_ack`, `drive_rejected`
  - Client messages: `pong`, `{"type":"subscribe","device_ids":[...]}`, `{"type":"drive","lease_id":"...","vx":-1..1,"wz":-1..1,"seq":123}`
