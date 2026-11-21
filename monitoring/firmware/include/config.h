// WiFi and backend settings from secrets.h, with a clear build error if any are missing.
#pragma once

#if !__has_include("secrets.h")
#error "include/secrets.h is missing. Copy include/secrets.h.example to include/secrets.h and fill it in."
#else
#include "secrets.h"

#if !defined(WIFI_SSID) || !defined(WIFI_USERNAME) || !defined(WIFI_PASSWORD) || !defined(API_URL) || !defined(DEVICE_TOKEN)
#error "include/secrets.h must define WIFI_SSID, WIFI_USERNAME, WIFI_PASSWORD, API_URL and DEVICE_TOKEN. Compare it with secrets.h.example."
#else
static_assert(sizeof(WIFI_SSID) > 1, "WIFI_SSID is empty in include/secrets.h");
static_assert(sizeof(WIFI_PASSWORD) > 1, "WIFI_PASSWORD is empty in include/secrets.h");
static_assert(sizeof(API_URL) > 1, "API_URL is empty in include/secrets.h");
static_assert(sizeof(DEVICE_TOKEN) > 1, "DEVICE_TOKEN is empty in include/secrets.h");
#endif
#endif
