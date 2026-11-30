// The Caretaker's wiring and watering settings. Unlike secrets.h, this file is committed:
// change a value here when the hardware or the garden changes.
#pragma once

// ====================================
// WIRING
// ====================================

// Soil moisture probe, analog
#define SOIL_PIN 4
// Pump relay. The relay board is active HIGH: HIGH switches the pump on.
#define PUMP_PIN 7
#define RELAY_ON HIGH
#define RELAY_OFF LOW
// The DS3231 clock shares the I2C bus with the AS7341 and BME280 (SDA 8, SCL 9).

// ====================================
// READINGS
// ====================================

// How often to read the sensors and send them to the backend. Reading them takes about
// 0.6 s (mostly the AS7341's two exposures) and sending a little more, so readings come
// a little slower than this.
#define READING_EVERY_MS 1000

// ====================================
// SOIL CALIBRATION
// ====================================

// Raw 12-bit readings from the probe in dry air (0 %) and in water (100 %). The serial
// output prints the raw value with every reading; hold the probe in each and copy them here.
#define SOIL_DRY_RAW 2560
#define SOIL_WET_RAW 978
// A raw value at or outside these means the probe is unplugged or shorted, not dry or wet
#define SOIL_RAW_MIN 50
#define SOIL_RAW_MAX 4045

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
// Start when the soil is below this, and only inside one of the windows of the day below,
// as local {start hour, end hour}: 6:00-9:00 and 18:00-21:00.
#define LOCAL_DRY_PCT 30
#define LOCAL_WINDOWS {{6, 9}, {18, 21}}
// Water in short pulses, letting each soak in, until the soil reaches this...
#define LOCAL_TARGET_PCT 70
#define LOCAL_PULSE_SECONDS 2
#define LOCAL_SOAK_MS 10000
// ...but never more than this many pulses in a row. If the soil still isn't wet then, the
// pump or the water supply is likely broken: stop until the next window.
#define LOCAL_MAX_PULSES 5
