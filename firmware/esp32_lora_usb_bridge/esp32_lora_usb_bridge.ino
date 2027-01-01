/*
 * Agri Robot - ESP32 USB-to-LoRa Receiver/Transceiver Bridge for Raspberry Pi
 * Connect via USB (/dev/ttyUSB0) and run gateway/bridge.py --transport serial.
 */
#include <SPI.h>
#include <LoRa.h>

static const long LORA_FREQ_HZ = 433E6;   // Must match soil nodes
static const int LORA_SYNC_WORD = 0xF3;

#define LORA_SS   5
#define LORA_RST  14
#define LORA_DIO0 26

String serialBuffer;

void setup() {
  Serial.begin(115200);
  LoRa.setPins(LORA_SS, LORA_RST, LORA_DIO0);
  if (!LoRa.begin(LORA_FREQ_HZ)) {
    Serial.println("{\"error\":\"lora_init_failed\"}");
    while (true) delay(1000);
  }
  LoRa.setSyncWord(LORA_SYNC_WORD);
  LoRa.enableCrc();
}

void loop() {
  // 1. LoRa -> Raspberry Pi Serial (uplinks from sensors/robot)
  int packetSize = LoRa.parsePacket();
  if (packetSize > 0) {
    String incoming;
    while (LoRa.available()) {
      incoming += (char)LoRa.read();
    }
    incoming.trim();
    if (incoming.length() > 0) {
      Serial.println(incoming);
    }
  }

  // 2. Raspberry Pi Serial -> LoRa (downlinks for commands/drive)
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch == '\n') {
      serialBuffer.trim();
      if (serialBuffer.length() > 0) {
        LoRa.beginPacket();
        LoRa.print(serialBuffer);
        LoRa.endPacket();
      }
      serialBuffer = "";
    } else if (ch != '\r') {
      serialBuffer += ch;
    }
  }
}
