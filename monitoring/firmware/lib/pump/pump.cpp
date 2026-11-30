#include "pump.h"

#include <Arduino.h>
#include <esp_timer.h>

static int pumpPin;
static int pumpOn;
static int64_t maxRunUs;

static esp_timer_handle_t offTimer;
static portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
// Guarded by lock: whether the pump is on, and the esp_timer_get_time() it stops at
static bool running = false;
static int64_t stopAtUs = 0;

static void stopPump(void *) {
  portENTER_CRITICAL(&lock);
  // A run extended just as this fired has a later stop; its own timer stops it
  if (running && esp_timer_get_time() >= stopAtUs - 1000) {
    digitalWrite(pumpPin, !pumpOn);
    running = false;
  }
  portEXIT_CRITICAL(&lock);
}

void pumpBegin(int pin, int onLevel, int maxSeconds) {
  pumpPin = pin;
  pumpOn = onLevel;
  maxRunUs = int64_t(maxSeconds) * 1000000;
  // Set the level before making it an output, so the relay doesn't click on for a moment
  digitalWrite(pumpPin, !pumpOn);
  pinMode(pumpPin, OUTPUT);

  const esp_timer_create_args_t args = {.callback = stopPump, .name = "pump_off"};
  ESP_ERROR_CHECK(esp_timer_create(&args, &offTimer));
}

void pumpRun(int seconds) {
  if (seconds <= 0) return;
  esp_timer_stop(offTimer);  // fails harmlessly when it isn't running

  portENTER_CRITICAL(&lock);
  int64_t now = esp_timer_get_time();
  int64_t from = running ? stopAtUs : now;
  stopAtUs = min(from + int64_t(seconds) * 1000000, now + maxRunUs);
  running = true;
  digitalWrite(pumpPin, pumpOn);
  int64_t remaining = stopAtUs - now;
  portEXIT_CRITICAL(&lock);

  ESP_ERROR_CHECK(esp_timer_start_once(offTimer, remaining));
}

bool pumpRunning() {
  portENTER_CRITICAL(&lock);
  bool on = running;
  portEXIT_CRITICAL(&lock);
  return on;
}
