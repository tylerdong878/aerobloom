#include "wifi_connect.h"

#include <Arduino.h>
#include <WiFi.h>
#include <esp_mac.h>

static bool tryConnect(const char *ssid, const char *username, const char *password) {
  WiFi.disconnect(true);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  if (strlen(username) > 0) {
    // no CA cert, so the server certificate is not verified
    WiFi.begin(ssid, WPA2_AUTH_PEAP, username, username, password);
  } else {
    WiFi.begin(ssid, password);
  }

  Serial.printf("Connecting to %s", ssid);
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

bool connectWiFi(const char *ssid, const char *username, const char *password) {
  static bool firstCall = true;
  if (firstCall) {
    firstCall = false;
    uint8_t mac[6];
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    Serial.printf("MAC %02X:%02X:%02X:%02X:%02X:%02X\n",
                  mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
    WiFi.onEvent([](WiFiEvent_t, WiFiEventInfo_t info) {
      Serial.printf("\nDisconnected, reason %d\n", info.wifi_sta_disconnected.reason);
    }, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
  }
  return tryConnect(ssid, username, password);
}

void reconnectWiFi() {
  Serial.println("Wi-Fi offline. Trying again...");
  WiFi.reconnect();
}
