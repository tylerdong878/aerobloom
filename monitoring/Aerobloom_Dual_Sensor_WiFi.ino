
#include <Wire.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <Adafruit_AS7341.h>
#include <Adafruit_BME280.h>
#include <ArduinoJson.h>

// ====================================
// AEROBLOOM WIFI SETTINGS
// ====================================


const char* WIFI_SSID = "YOUR_WIFI_NAME";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// Flask API running on Windows laptop
const char* API_URL =
  "http://YOUR_LAPTOP_IP:5055/api/readings";

// ====================================
// SENSOR CONFIGURATION
// ====================================

// Shared I2C pins
#define SDA_PIN 8
#define SCL_PIN 9

Adafruit_AS7341 lightSensor;
Adafruit_BME280 bme;

// ====================================
// CONNECT TO WIFI
// ====================================

void connectWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  Serial.print("Connecting to Wi-Fi");

  int attempts = 0;

  while (WiFi.status() != WL_CONNECTED &&
         attempts < 20) {
    delay(1000);
    Serial.print(".");
    attempts++;
  }

  Serial.println();

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("Wi-Fi connected!");

    Serial.print("ESP32 IP: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("Wi-Fi unavailable.");
  }
}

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
// COLLECT SENSOR DATA
// ====================================

bool collectSensorData(JsonDocument &doc) {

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

  doc["device_id"] = "aerobloom_esp32_01";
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

  return true;
}

// ====================================
// SEND JSON TO FLASK
// ====================================

void sendData(JsonDocument &doc) {

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println(
      "Wi-Fi offline. Upload skipped."
    );
    return;
  }

  String jsonPayload;
  serializeJson(doc, jsonPayload);

  WiFiClient client;
  HTTPClient http;

  http.setTimeout(5000);

  if (!http.begin(client, API_URL)) {
    Serial.println("HTTP setup failed!");
    return;
  }

  http.addHeader(
    "Content-Type",
    "application/json"
  );

  Serial.println("Sending data to Flask...");

  int responseCode = http.POST(jsonPayload);

  Serial.print("HTTP Response: ");
  Serial.println(responseCode);

  if (responseCode == 201) {
    Serial.println("Data saved successfully!");
  } else if (responseCode < 0) {
    Serial.print("Connection error: ");
    Serial.println(http.errorToString(responseCode));
  } else {
    Serial.print("Server response: ");
    Serial.println(http.getString());
  }

  http.end();
}

// ====================================
// SETUP
// ====================================

void setup() {
  Serial.begin(115200);
  delay(2000);

  Serial.println();
  Serial.println("========================");
  Serial.println("AEROBLOOM MONITORING");
  Serial.println("========================");

  initializeSensors();
  connectWiFi();

  Serial.println("System initialized!");
}

// ====================================
// MAIN LOOP
// ====================================

void loop() {
  JsonDocument doc;

  if (collectSensorData(doc)) {

    Serial.println();
    Serial.println("---- Sensor Readings ----");

    serializeJson(doc, Serial);
    Serial.println();

    sendData(doc);

  } else {
    Serial.println("Measurement failed.");
  }

  Serial.println("-------------------------");

  delay(5000);
}
