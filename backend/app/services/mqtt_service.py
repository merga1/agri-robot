import json
import logging
import math
import time
from datetime import datetime, timedelta
import paho.mqtt.client as mqtt
from ..config import settings
from ..database import SessionLocal
from .. import models, schemas
from . import alert_engine, geo, influx_service, push_service, scheduler_service
from .ws_manager import manager

logger = logging.getLogger(__name__)
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
ALLOWED_OPERATIONS = {"monitor", "seed", "weed", "spray"}
_DETAILS_VALIDATORS = {
    "monitor": schemas.MonitorDetailsIn,
    "seed": schemas.SeedDetailsIn,
    "weed": schemas.WeedDetailsIn,
    "spray": schemas.SprayDetailsIn,
}
_SOIL_BOUNDS = {
    "moisture": (0.0, 100.0),
    "ph": (0.0, 14.0),
    "temp": (-40.0, 85.0),
    "humidity": (0.0, 100.0),
    "n": (0.0, 5000.0),
    "p": (0.0, 5000.0),
    "k": (0.0, 5000.0),
    "battery": (0.0, 100.0),
}


def sanitize_soil_telemetry(data: dict) -> dict:
    """Filter soil telemetry fields to physically valid finite ranges."""
    cleaned: dict = {}
    if "ts" in data and not isinstance(data["ts"], bool) and isinstance(data["ts"], (int, float)):
        cleaned["ts"] = data["ts"]
    for key, (low, high) in _SOIL_BOUNDS.items():
        val = data.get(key)
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            continue
        fval = float(val)
        if math.isfinite(fval) and low <= fval <= high:
            cleaned[key] = round(fval, 3)
    return cleaned


def sanitize_crop_telemetry(data: dict) -> dict:
    """Filter crop telemetry fields (NDVI in -1..1, optional image_url)."""
    cleaned: dict = {}
    if "ts" in data and not isinstance(data["ts"], bool) and isinstance(data["ts"], (int, float)):
        cleaned["ts"] = data["ts"]
    ndvi = data.get("ndvi")
    if not isinstance(ndvi, bool) and isinstance(ndvi, (int, float)):
        fval = float(ndvi)
        if math.isfinite(fval) and -1.0 <= fval <= 1.0:
            cleaned["ndvi"] = round(fval, 4)
    if isinstance(data.get("image_url"), str) and data["image_url"].strip():
        cleaned["image_url"] = data["image_url"].strip()
    return cleaned


def _save_telemetry_sample(device_id: str, data: dict, ts_unix: int) -> None:
    fields = {k: data[k] for k in ("moisture", "ph", "temp", "humidity", "n", "p", "k", "battery", "ndvi") if k in data}
    if not fields:
        return
    db = SessionLocal()
    try:
        sample_ts = datetime.utcfromtimestamp(ts_unix)
        db.add(models.TelemetrySample(device_id=device_id, ts=sample_ts, **fields))
        cutoff = datetime.utcnow() - timedelta(days=30)
        db.query(models.TelemetrySample).filter(
            models.TelemetrySample.device_id == device_id,
            models.TelemetrySample.ts < cutoff,
        ).delete(synchronize_session=False)
        db.commit()
    except Exception as exc:
        logger.debug("TelemetrySample write skipped for %s: %s", device_id, exc)
    finally:
        db.close()


def _on_connect(c, userdata, flags, rc, props=None):
    logger.info("Connected to MQTT broker %s:%s (rc=%s)", settings.mqtt_host, settings.mqtt_port, rc)
    c.subscribe(
        [
            ("agri/+/telemetry/#", 0),
            ("agri/+/status", 0),
            ("agri/+/cmd/ack", 0),
            ("agri/+/operation", 0),
        ]
    )


def _on_disconnect(c, userdata, flags, rc, props=None):
    logger.warning("Disconnected from MQTT broker (rc=%s)", rc)

def _touch_device(device_id, online=True):
    db = SessionLocal()
    try:
        d = db.query(models.Device).filter_by(device_id=device_id).first()
        if d:
            d.last_seen = datetime.utcnow()
            d.online = online
            db.commit()
    finally:
        db.close()

def _update_device_status(device_id: str, data: dict):
    db = SessionLocal()
    try:
        d = db.query(models.Device).filter_by(device_id=device_id).first()
        if not d:
            return
        prev_mode = d.mode
        now = datetime.utcnow()
        d.last_seen = now
        d.status_updated_at = now
        d.online = bool(data.get("online", True))
        if "mode" in data and data["mode"] is not None:
            d.mode = str(data["mode"])
        if "battery" in data and data["battery"] is not None:
            d.battery = float(data["battery"])
        if "lat" in data and data["lat"] is not None:
            d.lat = float(data["lat"])
        if "lon" in data and data["lon"] is not None:
            d.lon = float(data["lon"])
        if "current_task" in data:
            d.current_task = data["current_task"]
        if isinstance(data.get("modules"), list):
            normalized = [
                str(m).strip().lower()
                for m in data["modules"]
                if str(m).strip().lower() in ALLOWED_OPERATIONS
            ]
            d.modules = normalized or ["monitor"]
        if "manual_drive" in data and data["manual_drive"] is not None:
            d.manual_drive = bool(data["manual_drive"])

        if (
            d.lat is not None
            and d.lon is not None
            and geo.is_valid_coord(d.lat, d.lon)
        ):
            latest_pos = (
                db.query(models.PositionLog)
                .filter_by(device_id=device_id)
                .order_by(models.PositionLog.ts.desc())
                .first()
            )
            cutoff = now - timedelta(days=30)
            db.query(models.PositionLog).filter(
                models.PositionLog.device_id == device_id,
                models.PositionLog.ts < cutoff,
            ).delete(synchronize_session=False)
            if latest_pos is None or (now - latest_pos.ts).total_seconds() >= 10:
                db.add(
                    models.PositionLog(
                        device_id=device_id,
                        lat=d.lat,
                        lon=d.lon,
                        ts=now,
                    )
                )

        db.commit()
        scheduler_service.update_runs_from_device_status(db, device_id, d.mode)

        if d.mode == "error" and prev_mode != "error" and d.owner_id is not None:
            push_service.notify_user(
                db,
                d.owner_id,
                title=f"{d.name} error",
                body=f"{d.name} reported an error state.",
                data={
                    "type": "robot",
                    "device_id": device_id,
                    "route": f"/robot/{device_id}",
                },
                channel_id="robot_events",
                category="robot",
                critical=True,
            )
    finally:
        db.close()

def _parse_event_datetime(raw: object) -> datetime:
    if isinstance(raw, (int, float)):
        return datetime.utcfromtimestamp(raw)
    if isinstance(raw, str):
        text = raw.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
            if dt.tzinfo is not None:
                from datetime import timezone as dt_tz
                dt = dt.astimezone(dt_tz.utc).replace(tzinfo=None)
            return dt
        except ValueError:
            pass
    return datetime.utcnow()


def _store_dead_letter(
    device_id: str,
    topic: str,
    raw_payload: str,
    error: str,
) -> None:
    db = SessionLocal()
    try:
        db.add(
            models.DeadLetterOperation(
                device_id=device_id,
                topic=topic,
                payload=raw_payload[:4000],
                error=error[:255],
            )
        )
        db.commit()
    finally:
        db.close()


def _record_operation(
    device_id: str,
    topic: str,
    raw_payload: str,
    data: dict,
) -> None:
    op_type = str(data.get("type", "")).strip().lower()
    if op_type not in ALLOWED_OPERATIONS:
        _store_dead_letter(device_id, topic, raw_payload, f"Unsupported operation type: {op_type}")
        return

    validator_cls = _DETAILS_VALIDATORS[op_type]
    raw_details = data.get("details")
    if not isinstance(raw_details, dict):
        _store_dead_letter(device_id, topic, raw_payload, "details must be a JSON object")
        return
    try:
        validated_details = validator_cls(**raw_details).model_dump(exclude_none=True)
    except Exception as exc:
        _store_dead_letter(device_id, topic, raw_payload, str(exc))
        return

    lat = data.get("lat")
    lon = data.get("lon")
    if lat is not None and lon is not None and geo.is_valid_coord(lat, lon):
        lat_val: float | None = float(lat)
        lon_val: float | None = float(lon)
    else:
        lat_val = None
        lon_val = None
    op_ts = _parse_event_datetime(data.get("ts"))

    db = SessionLocal()
    try:
        dev = db.query(models.Device).filter_by(device_id=device_id).first()
        if not dev:
            _store_dead_letter(device_id, topic, raw_payload, "Unknown device_id")
            return
        row = models.OperationLog(
            device_id=device_id,
            type=op_type,
            lat=lat_val,
            lon=lon_val,
            ts=op_ts,
            details=validated_details,
        )
        db.add(row)
        db.commit()
        db.refresh(row)

        manager.send_to_device_owner(
            device_id,
            {
                "type": "operation",
                "data": {
                    "id": row.id,
                    "device_id": row.device_id,
                    "type": row.type,
                    "lat": row.lat,
                    "lon": row.lon,
                    "ts": row.ts.isoformat(),
                    "details": row.details,
                },
                "ts": _extract_ts(data),
            },
        )
    finally:
        db.close()


def _extract_ts(data: dict) -> int:
    raw = data.get("ts")
    if isinstance(raw, (int, float)):
        return int(raw)
    return int(time.time())

def _on_message(c, userdata, msg):
    try:
        parts = msg.topic.split("/")        # agri/<id>/telemetry/soil
        device_id, kind = parts[1], parts[2]
    except Exception:
        return

    raw_text = (
        msg.payload.decode("utf-8", errors="replace")
        if isinstance(msg.payload, (bytes, bytearray))
        else str(msg.payload)
    )
    try:
        data = json.loads(raw_text)
        if not isinstance(data, dict):
            if kind == "operation":
                _store_dead_letter(device_id, msg.topic, raw_text, "Payload must be a JSON object")
            return
    except Exception as exc:
        if kind == "operation":
            _store_dead_letter(device_id, msg.topic, raw_text, f"Invalid JSON: {exc}")
        return

    raw_ts = data.get("ts")
    source_ts = float(raw_ts) if isinstance(raw_ts, (int, float)) and not isinstance(raw_ts, bool) else None
    ts = _extract_ts(data)
    if kind == "status":
        _update_device_status(device_id, data)
        manager.send_to_device_owner(
            device_id,
            {"type": "status", "device_id": device_id, "data": data, "ts": ts},
        )
    elif kind == "telemetry":
        _touch_device(device_id)
        subkind = parts[3] if len(parts) > 3 else ""
        if subkind == "soil":
            cleaned = sanitize_soil_telemetry(data)
            if not any(k in cleaned for k in _SOIL_BOUNDS):
                return
            influx_service.write_soil(device_id, cleaned, ts=source_ts)
            _save_telemetry_sample(device_id, cleaned, ts)
            alert_engine.evaluate(device_id, cleaned)
            data = cleaned
        elif subkind == "crop":
            cleaned = sanitize_crop_telemetry(data)
            if "ndvi" not in cleaned and "image_url" not in cleaned:
                return
            influx_service.write_crop(device_id, cleaned, ts=source_ts)
            _save_telemetry_sample(device_id, cleaned, ts)
            data = cleaned
        manager.send_to_device_owner(
            device_id,
            {"type": "telemetry", "device_id": device_id, "data": data, "ts": ts},
        )
    elif kind == "cmd" and parts[-1] == "ack":
        _touch_device(device_id)
        cmd_id = data.get("cmd_id")
        cmd_status = data.get("status")
        db = SessionLocal()
        try:
            cmd = db.query(models.Command).filter_by(cmd_id=cmd_id).first()
            if cmd:
                cmd.status = cmd_status or cmd.status
                db.commit()
                cmd_status = cmd.status
                scheduler_service.update_run_from_command_ack(db, cmd_id, cmd_status)
                if cmd_status == "done" and cmd.action in {"start", "goto", "run_mission"}:
                    dev = db.query(models.Device).filter_by(device_id=device_id).first()
                    dev_name = dev.name if dev else device_id
                    push_service.notify_user(
                        db,
                        cmd.user_id,
                        title=f"{dev_name} task finished",
                        body=f"Command '{cmd.action}' completed.",
                        data={
                            "type": "robot",
                            "device_id": device_id,
                            "route": f"/robot/{device_id}",
                        },
                        channel_id="robot_events",
                        category="robot",
                    )
        finally:
            db.close()
        manager.send_to_device_owner(
            device_id,
            {
                "type": "command_update",
                "data": {
                    "cmd_id": cmd_id,
                    "device_id": device_id,
                    "status": cmd_status,
                },
                "ts": ts,
            },
        )
    elif kind == "operation":
        _touch_device(device_id)
        _record_operation(device_id, msg.topic, raw_text, data)

def publish_command(device_id, cmd_id, action, params, qos: int = 1):
    client.publish(
        f"agri/{device_id}/cmd",
        json.dumps({"cmd_id": cmd_id, "action": action, "params": params}),
        qos=qos,
    )

def publish_drive(device_id: str, vx: float, wz: float, seq: int, ts: int):
    client.publish(
        f"agri/{device_id}/drive",
        json.dumps({"vx": vx, "wz": wz, "seq": seq, "ts": ts}),
        qos=0,
    )

def start():
    client.on_connect = _on_connect
    client.on_disconnect = _on_disconnect
    client.on_message = _on_message
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
    if settings.mqtt_tls_ca_cert:
        client.tls_set(ca_certs=settings.mqtt_tls_ca_cert)
    client.connect_async(settings.mqtt_host, settings.mqtt_port)
    client.loop_start()

def stop():
    client.loop_stop()
    client.disconnect()
