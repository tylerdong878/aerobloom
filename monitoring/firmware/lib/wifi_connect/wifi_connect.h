#pragma once

// Blocks until connected. Uses WIFI_SSID / WIFI_USERNAME / WIFI_PASSWORD from .env;
// an empty WIFI_USERNAME means a normal password network instead of WPA2-Enterprise.
void connectWiFi();
