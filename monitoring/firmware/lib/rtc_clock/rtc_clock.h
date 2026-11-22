#pragma once

#include <time.h>

// Starts the DS3231 on the Wire bus (call Wire.begin first) and sets the ESP32's clock from
// it. The DS3231 keeps UTC; tz is a POSIX TZ string for local time. Without a DS3231 the
// Caretaker still works, but has no trusted time until it reaches an NTP server.
void clockBegin(const char *tz);

// Keeps the clock right from NTP whenever WiFi is up. Call once, after WiFi has started
// (connected or not).
void clockSync(const char *tz);

// Call every loop: saves NTP time to the DS3231 after a sync.
void clockUpdate();

// The local time now, or false if the clock hasn't been set.
bool clockLocal(struct tm &local);
