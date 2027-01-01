"""LoRa frame encoding/decoding and translation to/from MQTT contracts."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import json
import math
import struct
import time
from typing import Any, Optional

# Binary soil frame:
# Magic(2B: 0xAA 0x55) | Version+Type(1B: 0x11) | DeviceId(16B ASCII null-padded) |
# Seq(H) | Moisture*10(h) | pH*100(h) | Temp*10(h) | Humidity(B) |
# N*10(H) | P*10(H) | K*10(H) | Battery_mV(H) | CRC16-CCITT(H)
BINARY_MAGIC = b"\xAA\x55"
BINARY_SOIL_TYPE = 0x11
BINARY_SOIL_STRUCT = struct.Struct("<2sB16sHhhhBHHHHH")

_FIELD_ALIASES = {
    "m": "moisture",
    "moist": "moisture",
    "moisture": "moisture",
    "ph": "ph",
    "tp": "temp",
    "t_c": "temp",
    "temp": "temp",
    "h": "humidity",
    "hum": "humidity",
    "humidity": "humidity",
    "n": "n",
    "p": "p",
    "k": "k",
    "bat": "battery",
    "vbat": "battery",
    "battery": "battery",
    "ndvi": "ndvi",
    "image_url": "image_url",
}

_SOIL_BOUNDS: dict[str, tuple[float, float]] = {
    "moisture": (0.0, 100.0),
    "ph": (0.0, 14.0),
    "temp": (-40.0, 85.0),
    "humidity": (0.0, 100.0),
    "n": (0.0, 5000.0),
    "p": (0.0, 5000.0),
    "k": (0.0, 5000.0),
    "battery": (0.0, 100.0),
}


@dataclass(frozen=True)
class MqttOutboundMessage:
    topic: str
    payload: dict[str, Any]
    qos: int
    device_id: str
    msg_type: str
    seq: Optional[int] = None


def crc16_ccitt(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def pack_binary_soil_frame(
    device_id: str,
    *,
    seq: int,
    moisture: float,
    ph: float,
    temp: float,
    humidity: int,
    n: float = 0.0,
    p: float = 0.0,
    k: float = 0.0,
    battery: float = 3.9,
) -> bytes:
    """Encode a compact 36-byte binary LoRa soil packet with CRC16."""
    dev_bytes = device_id.encode("ascii", errors="ignore")[:16].ljust(16, b"\x00")
    body = struct.pack(
        "<2sB16sHhhhBHHHH",
        BINARY_MAGIC,
        BINARY_SOIL_TYPE,
        dev_bytes,
        seq & 0xFFFF,
        int(round(moisture * 10)),
        int(round(ph * 100)),
        int(round(temp * 10)),
        max(0, min(100, int(round(humidity)))),
        max(0, int(round(n * 10))),
        max(0, int(round(p * 10))),
        max(0, int(round(k * 10))),
        max(0, int(round(battery * 1000))),
    )
    crc = crc16_ccitt(body)
    return body + struct.pack("<H", crc)


def _in_bounds(key: str, val: Any) -> Optional[float]:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    fval = float(val)
    if not math.isfinite(fval):
        return None
    bounds = _SOIL_BOUNDS.get(key)
    if bounds is not None and not (bounds[0] <= fval <= bounds[1]):
        return None
    return round(fval, 3)


def decode_lora_frame(
    raw: bytes | str,
    *,
    now_ts: Optional[int] = None,
) -> Optional[MqttOutboundMessage]:
    """Decode a binary or JSON LoRa uplink packet into an MQTT message."""
    ts = int(now_ts if now_ts is not None else time.time())

    if isinstance(raw, (bytes, bytearray)) and raw.startswith(BINARY_MAGIC):
        if len(raw) != BINARY_SOIL_STRUCT.size:
            return None
        fields = BINARY_SOIL_STRUCT.unpack(raw)
        magic, frame_type, dev_raw, seq, m10, ph100, t10, hum, n10, p10, k10, bat_mv, rx_crc = fields
        if magic != BINARY_MAGIC or frame_type != BINARY_SOIL_TYPE:
            return None
        if crc16_ccitt(bytes(raw[:-2])) != rx_crc:
            return None
        device_id = dev_raw.split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
        if not device_id:
            return None
        payload = {
            "ts": ts,
            "moisture": round(m10 / 10.0, 1),
            "ph": round(ph100 / 100.0, 2),
            "temp": round(t10 / 10.0, 1),
            "humidity": int(hum),
            "n": round(n10 / 10.0, 1),
            "p": round(p10 / 10.0, 1),
            "k": round(k10 / 10.0, 1),
            "battery": round(bat_mv / 1000.0, 2),
        }
        return MqttOutboundMessage(
            topic=f"agri/{device_id}/telemetry/soil",
            payload=payload,
            qos=0,
            device_id=device_id,
            msg_type="soil",
            seq=seq,
        )

    text = raw.decode("utf-8", errors="ignore").strip() if isinstance(raw, (bytes, bytearray)) else str(raw).strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None

    device_id = str(data.get("device_id") or data.get("id") or "").strip()
    if not device_id or "/" in device_id:
        return None

    seq_val = data.get("seq")
    seq = int(seq_val) if isinstance(seq_val, int) and not isinstance(seq_val, bool) else None
    msg_type = str(data.get("type") or data.get("t") or "soil").strip().lower()
    pkt_ts = data.get("ts")
    resolved_ts = int(pkt_ts) if isinstance(pkt_ts, (int, float)) and pkt_ts > 1_000_000_000 else ts

    if msg_type in {"soil", "telemetry"}:
        payload: dict[str, Any] = {"ts": resolved_ts}
        for raw_k, raw_v in data.items():
            canonical = _FIELD_ALIASES.get(raw_k)
            if canonical in _SOIL_BOUNDS:
                cleaned = _in_bounds(canonical, raw_v)
                if cleaned is not None:
                    payload[canonical] = cleaned
        if len(payload) <= 1:
            return None
        return MqttOutboundMessage(
            topic=f"agri/{device_id}/telemetry/soil",
            payload=payload,
            qos=0,
            device_id=device_id,
            msg_type="soil",
            seq=seq,
        )

    if msg_type == "crop":
        payload = {"ts": resolved_ts}
        ndvi = data.get("ndvi")
        if isinstance(ndvi, (int, float)) and not isinstance(ndvi, bool) and -1.0 <= float(ndvi) <= 1.0:
            payload["ndvi"] = round(float(ndvi), 4)
        if isinstance(data.get("image_url"), str):
            payload["image_url"] = data["image_url"]
        if len(payload) <= 1:
            return None
        return MqttOutboundMessage(
            topic=f"agri/{device_id}/telemetry/crop",
            payload=payload,
            qos=0,
            device_id=device_id,
            msg_type="crop",
            seq=seq,
        )

    if msg_type == "status":
        payload = {
            "ts": resolved_ts,
            "online": bool(data.get("online", True)),
            "mode": str(data.get("mode", "idle")),
        }
        for field_name in ("lat", "lon", "battery", "current_task", "modules", "manual_drive"):
            if field_name in data:
                payload[field_name] = data[field_name]
        return MqttOutboundMessage(
            topic=f"agri/{device_id}/status",
            payload=payload,
            qos=0,
            device_id=device_id,
            msg_type="status",
            seq=seq,
        )

    if msg_type in {"ack", "cmd_ack"}:
        cmd_id = data.get("cmd_id")
        status = data.get("status")
        if not cmd_id or not status:
            return None
        return MqttOutboundMessage(
            topic=f"agri/{device_id}/cmd/ack",
            payload={"cmd_id": str(cmd_id), "status": str(status)},
            qos=1,
            device_id=device_id,
            msg_type="ack",
            seq=seq,
        )

    if msg_type in {"operation", "op"}:
        op_type = data.get("op_type") or data.get("op")
        details = data.get("details")
        if not op_type or not isinstance(details, dict):
            return None
        payload = {
            "type": str(op_type),
            "ts": data.get("op_ts") or resolved_ts,
            "details": details,
        }
        if "lat" in data and "lon" in data:
            payload["lat"] = data["lat"]
            payload["lon"] = data["lon"]
        return MqttOutboundMessage(
            topic=f"agri/{device_id}/operation",
            payload=payload,
            qos=1,
            device_id=device_id,
            msg_type="operation",
            seq=seq,
        )

    return None


def encode_downlink_packet(device_id: str, kind: str, payload: dict[str, Any]) -> bytes:
    """Encode an MQTT cmd/drive message into a compact LoRa JSON line."""
    if kind == "cmd":
        frame = {
            "id": device_id,
            "t": "cmd",
            "cmd_id": payload.get("cmd_id"),
            "action": payload.get("action"),
            "params": payload.get("params", {}),
        }
    elif kind == "drive":
        frame = {
            "id": device_id,
            "t": "drive",
            "vx": payload.get("vx", 0.0),
            "wz": payload.get("wz", 0.0),
            "seq": payload.get("seq", 0),
            "ts": payload.get("ts", int(time.time())),
        }
    else:
        raise ValueError(f"Unsupported downlink kind: {kind}")
    return (json.dumps(frame, separators=(",", ":")) + "\n").encode("utf-8")


class PacketDeduplicator:
    """Suppress duplicate retransmitted LoRa packets per (device_id, msg_type, seq)."""

    def __init__(self, max_entries: int = 256) -> None:
        self._max_entries = max_entries
        self._seen: set[tuple[str, str, int]] = set()
        self._order: deque[tuple[str, str, int]] = deque()

    def is_duplicate(self, msg: MqttOutboundMessage) -> bool:
        if msg.seq is None:
            return False
        key = (msg.device_id, msg.msg_type, msg.seq)
        if key in self._seen:
            return True
        self._seen.add(key)
        self._order.append(key)
        while len(self._order) > self._max_entries:
            oldest = self._order.popleft()
            self._seen.discard(oldest)
        return False
