# Firmware & Raspberry Pi Gateway Setup

## 1. LoRa Soil Node (`esp32_soil_node/esp32_soil_node.ino`)
- Library dependencies (Arduino IDE / PlatformIO):
  - `LoRa` by Sandeep Mistry
  - `DHT sensor library` (if using DHT22/DHT11; swap easily for BME280/DS18B20)
- Calibrate before deploying to the field:
  - `MOISTURE_ADC_DRY` (in air) and `MOISTURE_ADC_WET` (in water)
  - `BATTERY_DIVIDER_RATIO` against a multimeter
  - `LORA_FREQ_HZ` matching your hardware (`433E6`, `868E6`, or `915E6`) and `LORA_SYNC_WORD` (`0xF3`)

## 2. Raspberry Pi Receiver Options
- **Option A — USB / UART Bridge (Recommended, plug-and-play):**
  Flash `esp32_lora_usb_bridge/esp32_lora_usb_bridge.ino` onto an ESP32 + SX127x board, plug it into the Raspberry Pi USB port (`/dev/ttyUSB0`), and run:
  ```bash
  cd /opt/agri-robot-platform/gateway
  cp .env.example .env
  python3 -m venv .venv && source .venv/bin/activate
  pip install -r requirements.txt
  python bridge.py --transport serial --port /dev/ttyUSB0 --mqtt-host <BROKER_IP>
  ```
- **Option B — Direct Raspberry Pi SPI SX127x HAT:**
  Enable SPI (`sudo raspi-config`), install `spidev`, set `LORA_TRANSPORT=spi` and `LORA_FREQ_MHZ=433.0` in `gateway/.env`, and run `python bridge.py`.

## 3. Install as Boot Service on Raspberry Pi
```bash
sudo cp gateway/agri-gateway.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now agri-gateway
journalctl -u agri-gateway -f
```
