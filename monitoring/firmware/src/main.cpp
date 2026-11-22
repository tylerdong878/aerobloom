
#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <Adafruit_AS7341.h>
#include <Adafruit_BME280.h>
#include <ArduinoJson.h>

#include "caretaker.h"
#include "config.h"
#include "pump.h"
#include "rtc_clock.h"
#include "wifi_connect.h"

// ====================================
// SENSOR CONFIGURATION
// ====================================

// Shared I2C pins
#define SDA_PIN 8
#define SCL_PIN 9

Adafruit_AS7341 lightSensor;
Adafruit_BME280 bme;

#define READING_EVERY_MS 5000
#define WIFI_RETRY_MS 60000

// millis() of the backend's last 201; the Caretaker waters on its own OFFLINE_AFTER_MS later
unsigned long lastBackendOkMs = 0;

// ====================================
// INITIALIZE SENSORS
// ====================================

void initializeSensors() {
  Wire.begin(SDA_PIN, SCL_PIN);

  // Initialize AS7341
  if (!lightSensor.begin()) {
    Serial.println("AS7341 not detected!");
    while (true) delay(1000);
  }

  lightSensor.setATIME(100);
  lightSensor.setASTEP(999);
  lightSensor.setGain(AS7341_GAIN_64X);

  Serial.println("AS7341 connected!");

  // Initialize BME280
  bool bmeFound = bme.begin(0x76, &Wire);

  if (!bmeFound) {
    bmeFound = bme.begin(0x77, &Wire);
  }

  if (!bmeFound) {
    Serial.println("BME280 not detected!");
    while (true) delay(1000);
  }

  Serial.println("BME280 connected!");
}

// ====================================
// SOIL MOISTURE
// ====================================

// 0-100 %, from the raw probe value between SOIL_DRY_RAW and SOIL_WET_RAW
float readSoilMoisture() {
  long total = 0;
  for (int i = 0; i < 8; i++) {
    total += analogRead(SOIL_PIN);
    delay(2);
  }
  float raw = total / 8.0F;
  float percent = (SOIL_DRY_RAW - raw) / float(SOIL_DRY_RAW - SOIL_WET_RAW) * 100.0F;
  percent = constrain(percent, 0.0F, 100.0F);

  Serial.printf("Soil: raw %.0f, %.1f%%\n", raw, percent);
  return percent;
}

// ====================================
// COLLECT SENSOR DATA
// ====================================

bool collectSensorData(JsonDocument &doc, float soilMoisture) {

  if (!lightSensor.readAllChannels()) {
    Serial.println("AS7341 reading failed!");
    return false;
  }

  float temperature = bme.readTemperature();
  float humidity = bme.readHumidity();
  float pressure = bme.readPressure() / 100.0F;

  if (isnan(temperature) ||
      isnan(humidity) ||
      isnan(pressure)) {
    Serial.println("BME280 reading failed!");
    return false;
  }

  doc["uptime_ms"] = millis();

  // AS7341 spectral measurements
  // Values are raw spectral counts
  doc["light_415nm"] =
    lightSensor.getChannel(AS7341_CHANNEL_415nm_F1);

  doc["light_445nm"] =
    lightSensor.getChannel(AS7341_CHANNEL_445nm_F2);

  doc["light_480nm"] =
    lightSensor.getChannel(AS7341_CHANNEL_480nm_F3);

  doc["light_515nm"] =
    lightSensor.getChannel(AS7341_CHANNEL_515nm_F4);

  doc["light_555nm"] =
    lightSensor.getChannel(AS7341_CHANNEL_555nm_F5);

  doc["light_590nm"] =
    lightSensor.getChannel(AS7341_CHANNEL_590nm_F6);

  doc["light_630nm"] =
    lightSensor.getChannel(AS7341_CHANNEL_630nm_F7);

  doc["light_680nm"] =
    lightSensor.getChannel(AS7341_CHANNEL_680nm_F8);

  doc["light_clear"] =
    lightSensor.getChannel(AS7341_CHANNEL_CLEAR);

  doc["light_nir"] =
    lightSensor.getChannel(AS7341_CHANNEL_NIR);

  // BME280 environmental measurements
  doc["air_temperature_c"] = temperature;
  doc["air_humidity_percent"] = humidity;
  doc["air_pressure_hpa"] = pressure;

  // Soil probe and pump: the backend waters this board's beds through the reply
  doc["soil_moisture_pct"] = round(soilMoisture * 10) / 10.0;
  doc["pump"] = true;

  return true;
}

// ====================================
// SEND JSON TO BACKEND
// ====================================

// True if the backend saved it. Its reply may say to water: water_seconds, now.
bool sendData(JsonDocument &doc) {

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println(
      "Wi-Fi offline. Upload skipped."
    );
    return false;
  }

  String jsonPayload;
  serializeJson(doc, jsonPayload);

  WiFiClient client;
  HTTPClient http;

  http.setTimeout(5000);

  if (!http.begin(client, API_URL)) {
    Serial.println("HTTP setup failed!");
    return false;
  }

  http.addHeader(
    "Content-Type",
    "application/json"
  );
  // Tells the backend which Caretaker this is, and so which garden the reading is for
  http.addHeader(
    "Authorization",
    "Bearer " DEVICE_TOKEN
  );

  Serial.println("Sending data to backend...");

  int responseCode = http.POST(jsonPayload);

  Serial.print("HTTP Response: ");
  Serial.println(responseCode);

  bool saved = responseCode == 201;
  if (saved) {
    Serial.println("Data saved successfully!");

    JsonDocument reply;
    DeserializationError error = deserializeJson(reply, http.getString());
    if (error) {
      Serial.print("Couldn't read the reply: ");
      Serial.println(error.c_str());
    } else {
      int waterSeconds = reply["water_seconds"] | 0;
      if (waterSeconds > 0) {
        Serial.printf("Pump: ON for %d s (asked by the backend)\n", waterSeconds);
        pumpRun(waterSeconds);
      }
    }
  } else if (responseCode < 0) {
    Serial.print("Connection error: ");
    Serial.println(http.errorToString(responseCode));
  } else {
    Serial.print("Server response: ");
    Serial.println(http.getString());
  }

  http.end();
  return saved;
}

// ====================================
// WATERING WITHOUT THE BACKEND
// ====================================

struct WateringWindow {
  int startHour, endHour;
};
const WateringWindow windows[] = LOCAL_WINDOWS;
const int windowCount = sizeof(windows) / sizeof(windows[0]);

// The local day and window of the last offline run, so each window waters once
int lastRunDay = -1;
int lastRunWindow = -1;

// When the backend hasn't answered for OFFLINE_AFTER_MS, water dry soil once per window
void waterOffline(float soilMoisture) {
  unsigned long silentMs = millis() - lastBackendOkMs;
  if (silentMs < OFFLINE_AFTER_MS) return;
  if (soilMoisture >= LOCAL_THRESHOLD_PCT || pumpRunning()) return;

  Serial.printf("No backend for %lu min and soil below %d%%: ",
                silentMs / 60000, LOCAL_THRESHOLD_PCT);

  struct tm local;
  if (!clockLocal(local)) {
    Serial.println("clock not set, so not watering.");
    return;
  }
  for (int i = 0; i < windowCount; i++) {
    if (local.tm_hour < windows[i].startHour || local.tm_hour >= windows[i].endHour) continue;
    if (lastRunDay == local.tm_yday && lastRunWindow == i) {
      Serial.println("already watered in this window.");
      return;
    }
    lastRunDay = local.tm_yday;
    lastRunWindow = i;
    Serial.printf("Pump: ON for %d s (offline)\n", LOCAL_WATER_SECONDS);
    pumpRun(LOCAL_WATER_SECONDS);
    return;
  }
  Serial.println("outside watering hours.");
}

// ====================================
// SETUP
// ====================================

void setup() {
  // Pump off before anything else
  pumpBegin(PUMP_PIN, RELAY_ON, PUMP_MAX_SECONDS);

  Serial.begin(115200);
  delay(2000);

  Serial.println();
  Serial.println("========================");
  Serial.println("AEROBLOOM MONITORING");
  Serial.println("========================");

  initializeSensors();
  clockBegin(GARDEN_TZ);
  analogReadResolution(10);  // SOIL_DRY_RAW and SOIL_WET_RAW are 10-bit

  if (!connectWiFi(WIFI_SSID, WIFI_USERNAME, WIFI_PASSWORD)) {
    Serial.println("Starting without Wi-Fi. Will keep trying.");
  }
  clockSync(GARDEN_TZ);

  Serial.println("System initialized!");
}

// ====================================
// MAIN LOOP
// ====================================

void loop() {
  static unsigned long lastReadingMs = 0;
  static unsigned long lastWiFiTryMs = 0;
  static bool first = true;

  clockUpdate();

  unsigned long now = millis();
  if (WiFi.status() != WL_CONNECTED && now - lastWiFiTryMs >= WIFI_RETRY_MS) {
    lastWiFiTryMs = now;
    reconnectWiFi();
  }

  if (!first && now - lastReadingMs < READING_EVERY_MS) {
    delay(20);
    return;
  }
  first = false;
  lastReadingMs = now;

  Serial.println();
  Serial.println("---- Sensor Readings ----");

  // The soil goes first and on its own, so a failed light or air reading can't stop watering
  float soilMoisture = readSoilMoisture();

  JsonDocument doc;
  if (collectSensorData(doc, soilMoisture)) {
    serializeJson(doc, Serial);
    Serial.println();

    if (sendData(doc)) lastBackendOkMs = millis();
  } else {
    Serial.println("Measurement failed.");
  }

  waterOffline(soilMoisture);
  if (pumpRunning()) Serial.println("Pump: running");

  Serial.println("-------------------------");
}
