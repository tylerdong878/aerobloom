#include "rtc_clock.h"

#include <Arduino.h>
#include <RTClib.h>
#include <Wire.h>
#include <esp_sntp.h>
#include <sys/time.h>

static RTC_DS3231 rtc;
static bool rtcFound = false;
static bool trusted = false;  // the ESP32's clock has been set from the DS3231 or NTP
static volatile bool synced = false;  // NTP set the clock; clockUpdate saves it to the DS3231

static void setSystemClock(time_t utc) {
  timeval now = {.tv_sec = utc, .tv_usec = 0};
  settimeofday(&now, nullptr);
  trusted = true;
}

static void printLocal(const char *label) {
  struct tm local;
  char text[32];
  if (clockLocal(local)) {
    strftime(text, sizeof(text), "%Y-%m-%d %H:%M:%S %Z", &local);
    Serial.printf("%s %s\n", label, text);
  }
}

void clockBegin(const char *tz) {
  setenv("TZ", tz, 1);
  tzset();

  rtcFound = rtc.begin(&Wire);
  if (!rtcFound) {
    Serial.println("DS3231 not detected! Offline watering waits for the clock to be set over WiFi.");
    return;
  }
  Serial.println("DS3231 connected!");

  if (rtc.lostPower()) {
    // Like the sketch this came from: the build's time is close enough until NTP fixes it.
    // __DATE__ and __TIME__ are the build laptop's local time, which TZ turns into UTC.
    DateTime built(F(__DATE__), F(__TIME__));
    struct tm local = {};
    local.tm_year = built.year() - 1900;
    local.tm_mon = built.month() - 1;
    local.tm_mday = built.day();
    local.tm_hour = built.hour();
    local.tm_min = built.minute();
    local.tm_sec = built.second();
    local.tm_isdst = -1;
    time_t utc = mktime(&local);
    rtc.adjust(DateTime(uint32_t(utc)));
    setSystemClock(utc);
    printLocal("DS3231 lost power, set to the build time:");
  } else {
    setSystemClock(rtc.now().unixtime());
    printLocal("Clock:");
  }
}

void clockSync(const char *tz) {
  // Runs in the network task, so the DS3231 write waits for clockUpdate in the loop
  sntp_set_time_sync_notification_cb([](timeval *) { synced = true; });
  // Syncs once WiFi is up, and again every hour
  configTzTime(tz, "pool.ntp.org", "time.nist.gov");
}

void clockUpdate() {
  if (!synced) return;
  synced = false;
  trusted = true;
  if (rtcFound) rtc.adjust(DateTime(uint32_t(time(nullptr))));
  printLocal("Clock set from NTP:");
}

bool clockLocal(struct tm &local) {
  if (!trusted) return false;
  time_t now = time(nullptr);
  localtime_r(&now, &local);
  return true;
}
