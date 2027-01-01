/*
 * Agri Robot - ESP32 Soil Sensor Node (LoRa Uplink)
 * Sends compact JSON matched to gateway/protocol.py every REPORT_INTERVAL_MS.
 * Required Arduino library: LoRa (by Sandeep Mistry), DHT sensor library.
 */
#include <SPI.h>
#include <LoRa.h>
#include <DHT.h>

// ---- Identity & Radio Config (match Raspberry Pi gateway) ----
static const char* DEVICE_ID = "node-001";
static const long LORA_FREQ_HZ = 433E6;   // 433E6, 868E6, or 915E6
static const int LORA_SYNC_WORD = 0xF3;
static const unsigned long REPORT_INTERVAL_MS = 60000; // 60s bench / 300000ms field

// ---- LoRa SX127x Pin Mapping (adjust for your ESP32 board) ----
#define LORA_SS   5
#define LORA_RST  14
#define LORA_DIO0 26

// ---- Sensor Pins & Calibration ----
#define MOISTURE_PIN 34
#define BATTERY_PIN  35
#define DHT_PIN      4
#define DHT_TYPE     DHT22

// Measure ADC values in dry air and water, then replace:
static const int MOISTURE_ADC_DRY = 3150;
static const int MOISTURE_ADC_WET = 1350;
static const float BATTERY_DIVIDER_RATIO = 2.0f;

// RS485 Modbus NPK/pH sensor (optional UART2)
#define RS485_RX 16
#define RS485_TX 17
#define RS485_DE_RE 21

DHT dht(DHT_PIN, DHT_TYPE);
uint16_t packetSeq = 0;

float readSoilMoisturePct() {
  int raw = analogRead(MOISTURE_PIN);
  float pct = 100.0f * (float)(MOISTURE_ADC_DRY - raw) / (float)(MOISTURE_ADC_DRY - MOISTURE_ADC_WET);
  if (pct < 0.0f) pct = 0.0f;
  if (pct > 100.0f) pct = 100.0f;
  return pct;
}

float readBatteryVoltage() {
  int raw = analogRead(BATTERY_PIN);
  return ((float)raw / 4095.0f) * 3.3f * BATTERY_DIVIDER_RATIO;
}

// Replace stub with your RS485 Modbus RTU frame query for your specific 7-in-1 soil probe.
bool readModbusSoilProbe(float* outPh, float* outN, float* outP, float* outK) {
  *outPh = 6.5f;
  *outN  = 18.0f;
  *outP  = 10.0f;
  *outK  = 24.0f;
  return true;
}

void setup() {
  Serial.begin(115200);
  dht.begin();
  analogReadResolution(12);

  LoRa.setPins(LORA_SS, LORA_RST, LORA_DIO0);
  if (!LoRa.begin(LORA_FREQ_HZ)) {
    Serial.println("LoRa init failed! Check wiring and frequency.");
    while (true) delay(1000);
  }
  LoRa.setSyncWord(LORA_SYNC_WORD);
  LoRa.enableCrc();
  Serial.println("Agri Soil Node ready.");
}

void loop() {
  packetSeq++;
  float moisture = readSoilMoisturePct();
  float battery  = readBatteryVoltage();
  float temp     = dht.readTemperature();
  float humidity = dht.readHumidity();

  if (isnan(temp)) temp = 24.0f;
  if (isnan(humidity)) humidity = 50.0f;

  float ph = 6.5f, n = 0.0f, p = 0.0f, k = 0.0f;
  readModbusSoilProbe(&ph, &n, &p, &k);

  char payload[220];
  snprintf(
    payload,
    sizeof(payload),
    "{\"id\":\"%s\",\"t\":\"soil\",\"seq\":%u,\"m\":%.1f,\"ph\":%.2f,\"tp\":%.1f,\"h\":%d,\"n\":%.1f,\"p\":%.1f,\"k\":%.1f,\"bat\":%.2f}",
    DEVICE_ID,
    packetSeq,
    moisture,
    ph,
    temp,
    (int)round(humidity),
    n,
    p,
    k,
    battery
  );

  LoRa.beginPacket();
  LoRa.print(payload);
  LoRa.endPacket();

  Serial.print("Sent LoRa packet: ");
  Serial.println(payload);

  delay(REPORT_INTERVAL_MS);
}
