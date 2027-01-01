import json
import time

from bridge import LoRaMqttBridge
from config import GatewayConfig
from lora_transport import LoRaTransport
from offline_buffer import OfflineBuffer
from protocol import (
    PacketDeduplicator,
    decode_lora_frame,
    encode_downlink_packet,
    pack_binary_soil_frame,
)


class FakeTransport(LoRaTransport):
    def __init__(self) -> None:
        self.sent: list[bytes] = []

    def open(self) -> None:
        pass

    def read_frame(self, timeout_seconds: float = 0.2):
        return None

    def send_frame(self, data: bytes) -> None:
        self.sent.append(data)

    def close(self) -> None:
        pass


class FakePublishResult:
    def __init__(self, rc: int = 0) -> None:
        self.rc = rc


class FakeMqttClient:
    def __init__(self) -> None:
        self.on_connect = None
        self.on_disconnect = None
        self.on_message = None
        self.published: list[tuple[str, str, int]] = []
        self.subscriptions: list[tuple[str, int]] = []

    def username_pw_set(self, username, password=None):
        pass

    def tls_set(self, ca_certs=None):
        pass

    def subscribe(self, topics):
        self.subscriptions.extend(topics)

    def publish(self, topic: str, payload: str, qos: int = 0):
        self.published.append((topic, payload, qos))
        return FakePublishResult(0)


def test_decode_compact_json_and_filter_noise():
    raw = json.dumps(
        {
            "id": "node-001",
            "t": "soil",
            "seq": 7,
            "m": 42.3,
            "ph": 99.0,  # out of bounds -> stripped
            "tp": 24.5,
            "h": 58,
            "n": 14.0,
            "p": 9.5,
            "k": 22.0,
            "bat": 3.85,
        }
    ).encode("utf-8")
    msg = decode_lora_frame(raw, now_ts=1735000000)
    assert msg is not None
    assert msg.topic == "agri/node-001/telemetry/soil"
    assert msg.qos == 0
    assert msg.payload["moisture"] == 42.3
    assert "ph" not in msg.payload
    assert msg.payload["n"] == 14.0
    assert msg.payload["battery"] == 3.85


def test_binary_soil_frame_roundtrip_and_crc_check():
    frame = pack_binary_soil_frame(
        "node-002",
        seq=19,
        moisture=37.5,
        ph=6.45,
        temp=22.4,
        humidity=61,
        n=12.5,
        p=8.0,
        k=19.5,
        battery=3.91,
    )
    decoded = decode_lora_frame(frame, now_ts=1735000100)
    assert decoded is not None
    assert decoded.device_id == "node-002"
    assert decoded.seq == 19
    assert decoded.payload["moisture"] == 37.5
    assert decoded.payload["ph"] == 6.45
    assert decoded.payload["battery"] == 3.91

    # Corrupt last byte (CRC) -> rejected
    bad_frame = frame[:-1] + bytes([frame[-1] ^ 0xFF])
    assert decode_lora_frame(bad_frame) is None


def test_dedup_offline_buffering_and_downlink(tmp_path):
    cfg = GatewayConfig(robot_link="lora", db_path=str(tmp_path / "q.db"))
    transport = FakeTransport()
    client = FakeMqttClient()
    buf = OfflineBuffer(cfg.db_path)
    bridge = LoRaMqttBridge(cfg, transport, buffer=buf, mqtt_client=client)

    raw = json.dumps({"id": "node-001", "t": "soil", "seq": 1, "m": 40.0}).encode("utf-8")

    # Disconnected -> buffered locally; duplicate seq ignored
    assert bridge.handle_raw_frame(raw, now_ts=1735000000) is True
    assert bridge.handle_raw_frame(raw, now_ts=1735000000) is False
    assert buf.count() == 1
    assert client.published == []

    # Reconnect drains offline queue + subscribes to robot downlink
    bridge._on_connect(client, None, None, 0)
    assert buf.count() == 0
    assert len(client.published) == 1
    assert client.published[0][0] == "agri/node-001/telemetry/soil"
    assert ("agri/+/cmd", 2) in client.subscriptions

    # Fresh drive packet forwarded over LoRa; stale drive packet dropped
    class FakeMsg:
        def __init__(self, topic: str, data: dict) -> None:
            self.topic = topic
            self.payload = json.dumps(data).encode("utf-8")

    bridge._on_mqtt_message(
        client,
        None,
        FakeMsg("agri/robot-001/drive", {"vx": 0.4, "wz": 0.0, "seq": 5, "ts": time.time()}),
    )
    bridge._on_mqtt_message(
        client,
        None,
        FakeMsg("agri/robot-001/drive", {"vx": 0.4, "wz": 0.0, "seq": 6, "ts": time.time() - 5.0}),
    )
    assert len(transport.sent) == 1
    assert b'"t":"drive"' in transport.sent[0]

    # Smoke-check encode_downlink_packet for cmd
    cmd_bytes = encode_downlink_packet("robot-001", "cmd", {"cmd_id": "abc", "action": "stop", "params": {}})
    assert b'"action":"stop"' in cmd_bytes
    buf.close()
