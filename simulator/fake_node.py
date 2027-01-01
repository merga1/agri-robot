"""Simulated soil node and agricultural robot for local testing without hardware.

Usage:
    python fake_node.py
    python fake_node.py --host localhost --port 1883 --node-id node-001 --robot-id robot-001
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
import random
import threading
import time
from typing import Any, Callable, Optional

import paho.mqtt.client as mqtt

DEFAULT_BASE_LAT = 9.03
DEFAULT_BASE_LON = 38.74
DEAD_MAN_TIMEOUT_SECONDS = 0.5


def generate_soil_payload(
    rng: random.Random | None = None,
    now_ts: int | None = None,
) -> dict[str, Any]:
    """Build a telemetry/soil payload matching docs/mqtt-topics.md."""
    r = rng or random
    return {
        "ts": int(now_ts if now_ts is not None else time.time()),
        "moisture": round(r.uniform(15.0, 60.0), 1),
        "ph": round(r.uniform(5.5, 7.5), 2),
        "temp": round(r.uniform(18.0, 32.0), 1),
        "humidity": r.randint(35, 80),
        "n": round(r.uniform(8.0, 45.0), 1),
        "p": round(r.uniform(5.0, 35.0), 1),
        "k": round(r.uniform(10.0, 60.0), 1),
        "ec": round(r.uniform(200.0, 2200.0), 1),
        "salinity": round(r.uniform(100.0, 1200.0), 1),
        "battery": round(r.uniform(3.5, 4.1), 2),
    }


class SimulatedRobot:
    """In-memory state machine for a simulated agricultural robot."""

    def __init__(
        self,
        device_id: str,
        *,
        base_lat: float = DEFAULT_BASE_LAT,
        base_lon: float = DEFAULT_BASE_LON,
        modules: list[str] | None = None,
        manual_drive: bool = True,
        publish_fn: Callable[[str, dict[str, Any], int], None] | None = None,
        now_fn: Callable[[], float] | None = None,
    ) -> None:
        self.device_id = device_id
        self.base_lat = base_lat
        self.base_lon = base_lon
        self.lat = base_lat
        self.lon = base_lon
        self.heading_rad = 0.0
        self.mode = "idle"
        self.battery = 86.0
        self.current_task: Optional[str] = None
        self.modules = modules or ["monitor", "seed"]
        self.manual_drive = manual_drive
        self._publish_fn = publish_fn or (lambda topic, payload, qos: None)
        self._now = now_fn or time.monotonic
        self._lock = threading.Lock()

        self._active_cmd_id: Optional[str] = None
        self._active_kind: Optional[str] = None
        self._waypoints: list[tuple[float, float]] = []
        self._waypoint_idx = 0
        self._task_started_at = 0.0

        self._vx = 0.0
        self._wz = 0.0
        self._last_drive_at = 0.0

    def status_payload(self, now_ts: int | None = None) -> dict[str, Any]:
        with self._lock:
            return self._status_payload_locked(now_ts)

    def _status_payload_locked(self, now_ts: int | None = None) -> dict[str, Any]:
        return {
            "ts": int(now_ts if now_ts is not None else time.time()),
            "online": True,
            "mode": self.mode,
            "lat": round(self.lat, 6),
            "lon": round(self.lon, 6),
            "battery": round(self.battery, 1),
            "current_task": self.current_task,
            "modules": list(self.modules),
            "manual_drive": self.manual_drive,
        }

    def _emit_ack(self, cmd_id: str | None, status: str) -> None:
        if not cmd_id:
            return
        self._publish_fn(
            f"agri/{self.device_id}/cmd/ack",
            {"cmd_id": cmd_id, "status": status},
            1,
        )

    def _emit_operation(self, op_type: str, details: dict[str, Any]) -> None:
        ts_iso = (
            datetime.now(timezone.utc)
            .isoformat()
            .replace("+00:00", "Z")
        )
        self._publish_fn(
            f"agri/{self.device_id}/operation",
            {
                "type": op_type,
                "lat": round(self.lat, 6),
                "lon": round(self.lon, 6),
                "ts": ts_iso,
                "details": details,
            },
            1,
        )

    def handle_command(self, payload: dict[str, Any]) -> None:
        cmd_id = payload.get("cmd_id")
        action = str(payload.get("action", "")).strip()
        params = payload.get("params") if isinstance(payload.get("params"), dict) else {}

        with self._lock:
            self._emit_ack(cmd_id, "accepted")
            now = self._now()

            if action == "emergency_stop":
                self._stop_all_locked("idle")
                self._emit_ack(cmd_id, "done")
                self._publish_fn(f"agri/{self.device_id}/status", self._status_payload_locked(), 0)
                return

            if action == "stop":
                self._stop_all_locked("idle")
                self._emit_ack(cmd_id, "done")
                self._publish_fn(f"agri/{self.device_id}/status", self._status_payload_locked(), 0)
                return

            if action == "pause":
                self._vx = 0.0
                self._wz = 0.0
                self.mode = "paused"
                self._emit_ack(cmd_id, "done")
                self._publish_fn(f"agri/{self.device_id}/status", self._status_payload_locked(), 0)
                return

            if action == "resume":
                if self.mode == "paused":
                    self.mode = "auto"
                self._emit_ack(cmd_id, "done")
                self._publish_fn(f"agri/{self.device_id}/status", self._status_payload_locked(), 0)
                return

            if action == "set_mode":
                target_mode = str(params.get("mode", "")).strip()
                if target_mode not in {"idle", "auto", "manual"}:
                    self._emit_ack(cmd_id, "failed")
                    return
                self._vx = 0.0
                self._wz = 0.0
                if target_mode != "auto":
                    self._active_cmd_id = None
                    self._active_kind = None
                    self._waypoints = []
                self.mode = target_mode
                self.current_task = "Manual drive" if target_mode == "manual" else None
                self._emit_ack(cmd_id, "done")
                self._publish_fn(f"agri/{self.device_id}/status", self._status_payload_locked(), 0)
                return

            if action == "start":
                self.mode = "auto"
                self.current_task = "Field scan"
                self._active_cmd_id = cmd_id
                self._active_kind = "start"
                self._waypoints = []
                self._task_started_at = now
                self._publish_fn(f"agri/{self.device_id}/status", self._status_payload_locked(), 0)
                return

            if action == "goto":
                lat = params.get("lat")
                lon = params.get("lon")
                if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
                    self._emit_ack(cmd_id, "failed")
                    return
                self.mode = "auto"
                self.current_task = "Moving to target"
                self._active_cmd_id = cmd_id
                self._active_kind = "goto"
                self._waypoints = [(float(lat), float(lon))]
                self._waypoint_idx = 0
                self._task_started_at = now
                self._publish_fn(f"agri/{self.device_id}/status", self._status_payload_locked(), 0)
                return

            if action == "return_to_base":
                self.mode = "returning"
                self.current_task = "Returning to base"
                self._active_cmd_id = cmd_id
                self._active_kind = "return_to_base"
                self._waypoints = [(self.base_lat, self.base_lon)]
                self._waypoint_idx = 0
                self._task_started_at = now
                self._publish_fn(f"agri/{self.device_id}/status", self._status_payload_locked(), 0)
                return

            if action == "run_mission":
                raw_wps = params.get("waypoints")
                if not isinstance(raw_wps, list) or not raw_wps:
                    self._emit_ack(cmd_id, "failed")
                    return
                parsed: list[tuple[float, float]] = []
                for pt in raw_wps:
                    if isinstance(pt, list) and len(pt) >= 2:
                        parsed.append((float(pt[0]), float(pt[1])))
                if not parsed:
                    self._emit_ack(cmd_id, "failed")
                    return
                mission_id = params.get("mission_id", "")
                self.mode = "auto"
                self.current_task = f"Mission #{mission_id}" if mission_id != "" else "Running mission"
                self._active_cmd_id = cmd_id
                self._active_kind = "run_mission"
                self._waypoints = parsed
                self._waypoint_idx = 0
                self._task_started_at = now
                self._publish_fn(f"agri/{self.device_id}/status", self._status_payload_locked(), 0)
                return

            self._emit_ack(cmd_id, "failed")

    def handle_drive(self, payload: dict[str, Any]) -> None:
        with self._lock:
            if self.mode != "manual":
                return
            vx = payload.get("vx", 0.0)
            wz = payload.get("wz", 0.0)
            if not isinstance(vx, (int, float)) or not isinstance(wz, (int, float)):
                return
            self._vx = max(-1.0, min(1.0, float(vx)))
            self._wz = max(-1.0, min(1.0, float(wz)))
            self._last_drive_at = self._now()

    def _stop_all_locked(self, next_mode: str = "idle") -> None:
        self.mode = next_mode
        self.current_task = None
        self._active_cmd_id = None
        self._active_kind = None
        self._waypoints = []
        self._waypoint_idx = 0
        self._vx = 0.0
        self._wz = 0.0

    def step(self, dt_seconds: float) -> None:
        """Advance simulated motion, dead-man timeout, and active tasks."""
        with self._lock:
            now = self._now()

            if self.mode == "manual":
                if now - self._last_drive_at > DEAD_MAN_TIMEOUT_SECONDS:
                    self._vx = 0.0
                    self._wz = 0.0
                if abs(self._vx) > 1e-4 or abs(self._wz) > 1e-4:
                    self.heading_rad += self._wz * dt_seconds * 0.8
                    # ~0.00001 deg ~ 1.11m; scale for visible map movement
                    step_deg = self._vx * dt_seconds * 0.00003
                    self.lat += math.cos(self.heading_rad) * step_deg
                    self.lon += math.sin(self.heading_rad) * step_deg
                    self.battery = max(5.0, self.battery - 0.02 * dt_seconds)
                return

            if self.mode == "paused":
                return

            if self._active_kind == "start":
                if now - self._task_started_at >= 1.5:
                    cmd_id = self._active_cmd_id
                    self._emit_operation("monitor", {"readings_count": random.randint(12, 30)})
                    self._stop_all_locked("idle")
                    self._emit_ack(cmd_id, "done")
                    self._publish_fn(f"agri/{self.device_id}/status", self._status_payload_locked(), 0)
                return

            if self._active_kind in {"goto", "return_to_base", "run_mission"} and self._waypoints:
                target_lat, target_lon = self._waypoints[self._waypoint_idx]
                dlat = target_lat - self.lat
                dlon = target_lon - self.lon
                dist = math.hypot(dlat, dlon)
                max_step = 0.00008 * max(dt_seconds, 0.1)
                if dist <= max_step or dist < 1e-6:
                    self.lat = target_lat
                    self.lon = target_lon
                    self._waypoint_idx += 1
                    if self._active_kind == "run_mission":
                        self._emit_operation("monitor", {"readings_count": random.randint(8, 20)})
                    if self._waypoint_idx >= len(self._waypoints):
                        cmd_id = self._active_cmd_id
                        kind = self._active_kind
                        if kind == "goto":
                            self._emit_operation("monitor", {"readings_count": 6})
                        self._stop_all_locked("idle")
                        self._emit_ack(cmd_id, "done")
                        self._publish_fn(f"agri/{self.device_id}/status", self._status_payload_locked(), 0)
                else:
                    ratio = max_step / dist
                    self.lat += dlat * ratio
                    self.lon += dlon * ratio
                self.battery = max(5.0, self.battery - 0.03 * dt_seconds)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Agri Robot MQTT hardware simulator")
    parser.add_argument("--host", default=os.getenv("MQTT_HOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MQTT_PORT", "1883")))
    parser.add_argument("--node-id", default=os.getenv("NODE_ID", "node-001"))
    parser.add_argument("--robot-id", default=os.getenv("ROBOT_ID", "robot-001"))
    parser.add_argument("--soil-interval", type=float, default=5.0)
    parser.add_argument("--status-interval", type=float, default=2.0)
    parser.add_argument("--modules", default="monitor,seed")
    parser.add_argument("--mode", choices=["both", "node", "robot"], default="both")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

    modules = [m.strip().lower() for m in args.modules.split(",") if m.strip()]

    def publish_json(topic: str, payload: dict[str, Any], qos: int = 0) -> None:
        client.publish(topic, json.dumps(payload), qos=qos)

    robot = SimulatedRobot(
        args.robot_id,
        modules=modules or ["monitor"],
        publish_fn=publish_json,
    )

    def on_connect(c, userdata, flags, rc, props=None):
        print(f"[simulator] connected to {args.host}:{args.port} (rc={rc})")
        if args.mode in {"both", "robot"}:
            c.subscribe(
                [
                    (f"agri/{args.robot_id}/cmd", 1),
                    (f"agri/{args.robot_id}/drive", 0),
                ]
            )
            print(f"[simulator] robot '{args.robot_id}' listening on cmd & drive")

    def on_message(c, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except Exception:
            return
        if not isinstance(payload, dict):
            return
        if msg.topic == f"agri/{args.robot_id}/cmd":
            print(f"[robot:{args.robot_id}] cmd -> {payload.get('action')}")
            robot.handle_command(payload)
        elif msg.topic == f"agri/{args.robot_id}/drive":
            robot.handle_drive(payload)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(args.host, args.port)
    client.loop_start()

    last_soil = 0.0
    last_status = 0.0
    last_step = time.monotonic()

    try:
        while True:
            now = time.monotonic()
            dt = now - last_step
            last_step = now

            if args.mode in {"both", "robot"}:
                robot.step(dt)
                if now - last_status >= args.status_interval:
                    last_status = now
                    publish_json(f"agri/{args.robot_id}/status", robot.status_payload(), qos=0)

            if args.mode in {"both", "node"} and (now - last_soil >= args.soil_interval):
                last_soil = now
                soil = generate_soil_payload()
                publish_json(f"agri/{args.node_id}/telemetry/soil", soil, qos=0)
                publish_json(
                    f"agri/{args.node_id}/status",
                    {
                        "ts": soil["ts"],
                        "online": True,
                        "mode": "idle",
                        "lat": DEFAULT_BASE_LAT + 0.0002,
                        "lon": DEFAULT_BASE_LON + 0.0002,
                        "battery": soil["battery"],
                    },
                    qos=0,
                )
                print(
                    f"[node:{args.node_id}] moisture={soil['moisture']}% "
                    f"ph={soil['ph']} n={soil['n']} p={soil['p']} k={soil['k']}"
                )

            time.sleep(0.1)
    except KeyboardInterrupt:
        print("\n[simulator] stopped.")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
