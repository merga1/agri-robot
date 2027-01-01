"""Configuration for the Raspberry Pi LoRa-to-MQTT gateway."""

from __future__ import annotations

from dataclasses import dataclass
import os


def _load_env_file(path: str) -> None:
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip()
            if key and key not in os.environ:
                os.environ[key] = val


@dataclass
class GatewayConfig:
    lora_transport: str = "serial"  # serial | spi
    serial_port: str = "/dev/ttyUSB0"
    serial_baud: int = 115200
    spi_bus: int = 0
    spi_device: int = 0
    lora_freq_mhz: float = 433.0
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str = ""
    mqtt_password: str = ""
    mqtt_tls_ca_cert: str = ""
    robot_link: str = "wifi"  # wifi | lora
    db_path: str = "./gateway_queue.db"
    max_drive_age_seconds: float = 0.3

    @classmethod
    def from_env(cls, env_file: str = ".env") -> "GatewayConfig":
        _load_env_file(env_file)
        return cls(
            lora_transport=os.getenv("LORA_TRANSPORT", "serial").strip().lower(),
            serial_port=os.getenv("SERIAL_PORT", "/dev/ttyUSB0").strip(),
            serial_baud=int(os.getenv("SERIAL_BAUD", "115200")),
            spi_bus=int(os.getenv("SPI_BUS", "0")),
            spi_device=int(os.getenv("SPI_DEVICE", "0")),
            lora_freq_mhz=float(os.getenv("LORA_FREQ_MHZ", "433.0")),
            mqtt_host=os.getenv("MQTT_HOST", "localhost").strip(),
            mqtt_port=int(os.getenv("MQTT_PORT", "1883")),
            mqtt_username=os.getenv("MQTT_USERNAME", "").strip(),
            mqtt_password=os.getenv("MQTT_PASSWORD", ""),
            mqtt_tls_ca_cert=os.getenv("MQTT_TLS_CA_CERT", "").strip(),
            robot_link=os.getenv("ROBOT_LINK", "wifi").strip().lower(),
            db_path=os.getenv("GATEWAY_DB_PATH", "./gateway_queue.db").strip(),
        )
