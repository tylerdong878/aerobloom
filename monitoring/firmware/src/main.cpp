#include <Arduino.h>
#include <HTTPClient.h>
#include <WiFi.h>
#include <esp_mac.h>

bool connectWiFi() {
  WiFi.disconnect(true);
  WiFi.mode(WIFI_STA);
  // no CA cert, so the server certificate is not verified
  WiFi.begin(WIFI_SSID, WPA2_AUTH_PEAP, WIFI_USERNAME, WIFI_USERNAME, WIFI_PASSWORD);

  Serial.printf("Connecting to %s", WIFI_SSID);
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED) {
    if (millis() - start > 30000) {
      Serial.printf("\nFailed, status %d\n", WiFi.status());
      return false;
    }
    delay(500);
    Serial.print(".");
  }
  Serial.printf("\nConnected, IP %s, RSSI %d dBm\n",
                WiFi.localIP().toString().c_str(), WiFi.RSSI());
  return true;
}

void checkInternet() {
  configTime(0, 0, "pool.ntp.org");
  struct tm t;
  if (getLocalTime(&t, 10000)) {
    char buf[32];
    strftime(buf, sizeof(buf), "%Y-%m-%d %H:%M:%S UTC", &t);
    Serial.printf("Time from NTP: %s\n", buf);
  } else {
    Serial.println("NTP failed");
  }

  HTTPClient http;
  http.begin("http://ifconfig.me/ip");
  http.setUserAgent("curl/8.0");
  int code = http.GET();
  if (code == 200) {
    Serial.printf("Public IP: %s\n", http.getString().c_str());
  } else {
    Serial.printf("HTTP failed, code %d\n", code);
  }
  http.end();
}

void setup() {
  Serial.begin(115200);
  delay(2000);
  uint8_t mac[6];
  esp_read_mac(mac, ESP_MAC_WIFI_STA);
  Serial.printf("MAC %02X:%02X:%02X:%02X:%02X:%02X\n",
                mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
  WiFi.onEvent([](WiFiEvent_t, WiFiEventInfo_t info) {
    Serial.printf("\nDisconnected, reason %d\n", info.wifi_sta_disconnected.reason);
  }, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
  while (!connectWiFi()) delay(5000);
  checkInternet();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("WiFi dropped, reconnecting");
    while (!connectWiFi()) delay(5000);
  }
  delay(1000);
}
