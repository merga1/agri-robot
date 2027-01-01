"""Raspberry Pi LoRa-to-MQTT Gateway Service."""

from __future__ import annotations

import argparse
import json
import logging
import time
from typing import Optional

import paho.mqtt.client as mqtt

from config import GatewayConfig
from lora_transport import LoRaTransport, SerialLoRaTransport, SpiSx127xTransport
from offline_buffer import OfflineBuffer
from protocol import PacketDeduplicator, decode_lora_frame, encode_downlink_packet

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("agri-gateway")


class LoRaMqttBridge:
    def __init__(
        self,
        config: GatewayConfig,
        transport: LoRaTransport,
        buffer: Optional[OfflineBuffer] = None,
        mqtt_client: Optional[mqtt.Client] = None,
    ) -> None:
        self.config = config
        self.transport = transport
        self.buffer = buffer or OfflineBuffer(config.db_path)
        self.dedup = PacketDeduplicator()
        self.connected = False

        self.client = mqtt_client or mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        if config.mqtt_username:
            self.client.username_pw_set(config.mqtt_username, config.mqtt_password)
        if config.mqtt_tls_ca_cert:
            self.client.tls_set(ca_certs=config.mqtt_tls_ca_cert)

        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_mqtt_message

    def _on_connect(self, c, userdata, flags, rc, props=None) -> None:
        self.connected = True
        logger.info("Connected to MQTT broker %s:%s", self.config.mqtt_host, self.config.mqtt_port)
        if self.config.robot_link == "lora":
            c.subscribe([("agri/+/cmd", 2), ("agri/+/drive", 0)])
            logger.info("Subscribed to agri/+/cmd & agri/+/drive for LoRa robot downlink")
        drained = self.buffer.drain(self._publish_raw)
        if drained:
            logger.info("Replayed %d buffered messages after reconnect", drained)

    def _on_disconnect(self, c, userdata, flags, rc, props=None) -> None:
        self.connected = False
        logger.warning("Disconnected from MQTT broker (rc=%s); buffering uplinks locally", rc)

    def _on_mqtt_message(self, c, userdata, msg) -> None:
        if self.config.robot_link != "lora":
            return
        parts = msg.topic.split("/")
        if len(parts) < 3:
            return
        device_id, kind = parts[1], parts[2]
        if kind not in {"cmd", "drive"}:
            return
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except Exception:
            return
        if not isinstance(payload, dict):
            return
        if kind == "drive":
            pkt_ts = payload.get("ts")
            if isinstance(pkt_ts, (int, float)):
                age = time.time() - float(pkt_ts)
                if age > self.config.max_drive_age_seconds:
                    return
        frame = encode_downlink_packet(device_id, kind, payload)
        self.transport.send_frame(frame)

    def _publish_raw(self, topic: str, payload_json: str, qos: int) -> bool:
        if not self.connected:
            return False
        info = self.client.publish(topic, payload_json, qos=qos)
        return info.rc == mqtt.MQTT_ERR_SUCCESS

    def handle_raw_frame(self, raw: bytes, *, now_ts: Optional[int] = None) -> bool:
        msg = decode_lora_frame(raw, now_ts=now_ts)
        if msg is None:
            return False
        if self.dedup.is_duplicate(msg):
            logger.debug("Dropped duplicate %s seq=%s for %s", msg.msg_type, msg.seq, msg.device_id)
            return False

        payload_json = json.dumps(msg.payload, separators=(",", ":"))
        if self._publish_raw(msg.topic, payload_json, msg.qos):
            logger.info("Published %s -> %s", msg.device_id, msg.topic)
            return True

        self.buffer.enqueue(msg.topic, msg.payload, msg.qos)
        logger.info("Buffered %s offline (queue=%d)", msg.topic, self.buffer.count())
        return True

    def run_forever(self) -> None:
        self.transport.open()
        self.client.connect_async(self.config.mqtt_host, self.config.mqtt_port)
        self.client.loop_start()
        try:
            while True:
                if self.connected and self.buffer.count() > 0:
                    self.buffer.drain(self._publish_raw)
                raw = self.transport.read_frame(timeout_seconds=0.2)
                if raw:
                    self.handle_raw_frame(raw)
                else:
                    time.sleep(0.05)
        except KeyboardInterrupt:
            logger.info("Gateway stopped by user.")
        finally:
            self.client.loop_stop()
            self.client.disconnect()
            self.transport.close()
            self.buffer.close()


def _build_transport(cfg: GatewayConfig) -> LoRaTransport:
    if cfg.lora_transport == "spi":
        return SpiSx127xTransport(
            bus=cfg.spi_bus,
            device=cfg.spi_device,
            freq_mhz=cfg.lora_freq_mhz,
        )
    return SerialLoRaTransport(port=cfg.serial_port, baudrate=cfg.serial_baud)


def main() -> None:
    parser = argparse.ArgumentParser(description="Agri Robot Raspberry Pi LoRa-to-MQTT bridge")
    parser.add_argument("--env", default=".env")
    parser.add_argument("--transport", choices=["serial", "spi"])
    parser.add_argument("--port")
    parser.add_argument("--mqtt-host")
    parser.add_argument("--mqtt-port", type=int)
    args = parser.parse_args()

    cfg = GatewayConfig.from_env(args.env)
    if args.transport:
        cfg.lora_transport = args.transport
    if args.port:
        cfg.serial_port = args.port
    if args.mqtt_host:
        cfg.mqtt_host = args.mqtt_host
    if args.mqtt_port:
        cfg.mqtt_port = args.mqtt_port

    bridge = LoRaMqttBridge(cfg, _build_transport(cfg))
    bridge.run_forever()


if __name__ == "__main__":
    main()
