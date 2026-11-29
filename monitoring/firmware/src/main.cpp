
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
// A sensor that didn't start is left out of the readings; the rest keep working
bool lightOK = false;
bool bmeOK = false;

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
  lightOK = lightSensor.begin();
  if (lightOK) {
    lightSensor.setATIME(100);
    lightSensor.setASTEP(999);
    lightSensor.setGain(AS7341_GAIN_64X);
    Serial.println("AS7341 connected!");
  } else {
    Serial.println("AS7341 not detected! Sending readings without light.");
  }

  // Initialize BME280
  bmeOK = bme.begin(0x76, &Wire) || bme.begin(0x77, &Wire);
  if (bmeOK) {
    Serial.println("BME280 connected!");
  } else {
    Serial.println("BME280 not detected! Sending readings without air.");
  }

  pinMode(SOIL_PIN, INPUT);
  analogReadResolution(12);  // SOIL_DRY_RAW and SOIL_WET_RAW are 12-bit
}

// ====================================
// SOIL MOISTURE
// ====================================

// 0-100 %, from the raw probe value between SOIL_DRY_RAW and SOIL_WET_RAW. NAN when the
// raw value says the probe is unplugged or shorted.
float readSoilMoisture() {
  long total = 0;
  for (int i = 0; i < 20; i++) {
    total += analogRead(SOIL_PIN);
    delay(2);
  }
  int raw = total / 20;

  if (raw <= SOIL_RAW_MIN || raw >= SOIL_RAW_MAX) {
    Serial.printf("Soil sensor error! raw %d\n", raw);
    return NAN;
  }

  float percent = (SOIL_DRY_RAW - raw) * 100.0F / (SOIL_DRY_RAW - SOIL_WET_RAW);
  percent = constrain(percent, 0.0F, 100.0F);

  Serial.printf("Soil: raw %d, %.1f%%\n", raw, percent);
  return percent;
}

// ====================================
// COLLECT SENSOR DATA
// ====================================

// AS7341 spectral measurements, raw counts
void addLight(JsonDocument &doc) {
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
}

// Fills in what the sensors read; a sensor that's missing or failed is left out
void collectSensorData(JsonDocument &doc, float soilMoisture) {
  doc["uptime_ms"] = millis();

  if (lightOK && lightSensor.readAllChannels()) {
    addLight(doc);
  } else if (lightOK) {
    Serial.println("AS7341 reading failed!");
  }

  if (bmeOK) {
    float temperature = bme.readTemperature();
    float humidity = bme.readHumidity();
    float pressure = bme.readPressure() / 100.0F;

    if (isnan(temperature) || isnan(humidity) || isnan(pressure)) {
      Serial.println("BME280 reading failed!");
    } else {
      doc["air_temperature_c"] = temperature;
      doc["air_humidity_percent"] = humidity;
      doc["air_pressure_hpa"] = pressure;
    }
  }

  // Soil probe and pump: the backend waters this board's beds through the reply
  if (!isnan(soilMoisture)) {
    doc["soil_moisture_pct"] = round(soilMoisture * 10) / 10.0;
  }
  doc["pump"] = true;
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

// The window of the day it is, or -1 outside them
int currentWindow(const struct tm &local) {
  for (int i = 0; i < windowCount; i++) {
    if (local.tm_hour >= windows[i].startHour && local.tm_hour < windows[i].endHour) return i;
  }
  return -1;
}

// IDLE: waiting for dry soil. SOAKING: a pulse ran; wait, then check again.
// LOCKOUT: too many pulses or a soil sensor error; nothing until the next window.
enum LocalState { IDLE, SOAKING, LOCKOUT };
LocalState localState = IDLE;
int pulses = 0;
unsigned long soakFromMs = 0;  // millis() the last pulse ends

void startPulse() {
  if (pulses >= LOCAL_MAX_PULSES) {
    localState = LOCKOUT;
    Serial.printf("SAFETY: %d pulses and the soil is still below %d%%. "
                  "No more offline watering until the next window.\n",
                  LOCAL_MAX_PULSES, LOCAL_TARGET_PCT);
    return;
  }
  pulses++;
  Serial.printf("Pump: ON for %d s (offline, pulse %d of %d)\n",
                LOCAL_PULSE_SECONDS, pulses, LOCAL_MAX_PULSES);
  pumpRun(LOCAL_PULSE_SECONDS);
  localState = SOAKING;
  soakFromMs = millis() + LOCAL_PULSE_SECONDS * 1000UL;
}

// When the backend hasn't answered for OFFLINE_AFTER_MS, water dry soil inside the windows:
// short pulses with a soak after each, until LOCAL_TARGET_PCT or LOCAL_MAX_PULSES.
void waterOffline(float soilMoisture) {
  unsigned long silentMs = millis() - lastBackendOkMs;
  bool offline = silentMs >= OFFLINE_AFTER_MS;
  struct tm local;
  bool clockSet = clockLocal(local);
  int window = clockSet ? currentWindow(local) : -1;

  // The backend is back or the window is over: a cycle in progress ends, and a lockout too
  if (!offline || window < 0) {
    if (localState != IDLE) {
      Serial.println(offline ? "Watering window over: offline watering stopped."
                             : "Backend is back: offline watering stopped.");
    }
    localState = IDLE;
    pulses = 0;
    if (offline && soilMoisture < LOCAL_DRY_PCT) {
      Serial.printf("No backend for %lu min and soil below %d%%, but %s\n", silentMs / 60000,
                    LOCAL_DRY_PCT, clockSet ? "outside watering hours." : "the clock isn't set.");
    }
    return;
  }

  if (isnan(soilMoisture)) {
    if (localState != LOCKOUT) {
      Serial.println("Soil sensor error: no offline watering until the next window.");
    }
    localState = LOCKOUT;
    return;
  }

  if (soilMoisture >= LOCAL_TARGET_PCT) {
    if (localState != IDLE) Serial.println("Target moisture reached!");
    localState = IDLE;
    pulses = 0;
    return;
  }

  switch (localState) {
  case IDLE:
    if (soilMoisture < LOCAL_DRY_PCT && !pumpRunning()) {
      Serial.printf("No backend for %lu min and soil below %d%%: watering on our own.\n",
                    silentMs / 60000, LOCAL_DRY_PCT);
      startPulse();
    }
    break;
  case SOAKING:
    // Signed, since soakFromMs is in the future while the pulse runs
    if (long(millis() - soakFromMs) >= long(LOCAL_SOAK_MS)) startPulse();
    break;
  case LOCKOUT:
    Serial.println("Offline watering locked out until the next window.");
    break;
  }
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

  float soilMoisture = readSoilMoisture();

  JsonDocument doc;
  collectSensorData(doc, soilMoisture);
  serializeJson(doc, Serial);
  Serial.println();

  if (sendData(doc)) lastBackendOkMs = millis();

  waterOffline(soilMoisture);
  if (pumpRunning()) Serial.println("Pump: running");

  Serial.println("-------------------------");
}
