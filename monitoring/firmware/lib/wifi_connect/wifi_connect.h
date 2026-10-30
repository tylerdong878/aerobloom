#pragma once

// Blocks until connected. An empty username means a normal password network instead of
// WPA2-Enterprise.
void connectWiFi(const char *ssid, const char *username, const char *password);
