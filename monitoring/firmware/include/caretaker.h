// The Caretaker's wiring and watering settings. Unlike secrets.h, this file is committed:
// change a value here when the hardware or the garden changes.
#pragma once

// ====================================
// WIRING
// ====================================

// Soil moisture probe, analog. A0 is GPIO1 on the ESP32-S3.
#define SOIL_PIN A0
// Pump relay. The relay board is active LOW: LOW switches the pump on.
#define PUMP_PIN 7
#define RELAY_ON LOW
#define RELAY_OFF HIGH
// The DS3231 clock shares the I2C bus with the AS7341 and BME280 (SDA 8, SCL 9).

// ====================================
// SOIL CALIBRATION
// ====================================

// Raw 10-bit readings from the probe in dry air (0 %) and in water (100 %). The serial
// output prints the raw value with every reading; hold the probe in each and copy them here.
#define SOIL_DRY_RAW 417
#define SOIL_WET_RAW 250

// ====================================
// CLOCK
// ====================================

// The garden's timezone as a POSIX TZ string, for the offline watering windows below.
// Boston: "EST5EDT,M3.2.0,M11.1.0". Others: search "posix tz string <city>".
#define GARDEN_TZ "EST5EDT,M3.2.0,M11.1.0"

// ====================================
// WATERING
// ====================================

// The longest the pump runs in one go, however long it's asked to. The backend's longest
// is 120 s (water_seconds on a bed).
#define PUMP_MAX_SECONDS 120

// Normally the backend decides when to water and says so in its reply. If it hasn't
// answered for this long, the Caretaker waters on its own by the rules below, so the garden
// still gets water when the WiFi or the laptop is down.
#define OFFLINE_AFTER_MS (5UL * 60 * 1000)
// Water when the soil is below this...
#define LOCAL_THRESHOLD_PCT 30
// ...for this long...
#define LOCAL_WATER_SECONDS 40
// ...once in each of these windows of the day, as local {start hour, end hour}: 6:00-9:00
// and 18:00-21:00.
#define LOCAL_WINDOWS {{6, 9}, {18, 21}}
