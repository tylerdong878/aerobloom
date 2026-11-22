#pragma once

// Tries to connect for up to 30 seconds and says whether it did. An empty username means a
// normal password network instead of WPA2-Enterprise. If it didn't, call reconnectWiFi()
// now and then; the Caretaker keeps working without WiFi in the meantime.
bool connectWiFi(const char *ssid, const char *username, const char *password);

// Starts another attempt with the same network and login, without waiting for it.
void reconnectWiFi();
