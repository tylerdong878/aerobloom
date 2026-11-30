# monitoring/

ESP32-S3 firmware, sensor drivers, and pump control. The Caretaker.

The ESP32 reads the light sensor, the temperature/humidity sensor and the soil moisture
probe about every second (`READING_EVERY_MS` in `caretaker.h`) and sends the readings over
WiFi to the AeroBloom backend (`app/backend`), which saves them. The web app shows them on
its Sensors page and on each bed in the Overview. The backend's reply says when to run the
pump. If the backend can't be reached, the ESP32 waters on its own schedule, using the
DS3231 clock.

- `firmware/` is the C++ code that goes on the ESP32, built with [PlatformIO](https://platformio.org)
- `firmware/include/caretaker.h` holds the soil probe and pump pins, the soil calibration,
  the timezone and the offline watering rules. The I2C pins are in `firmware/src/main.cpp`
- The receiving end is `app/backend/routers/monitoring.py`

## Wiring

| Part | ESP32-S3 pin |
| --- | --- |
| AS7341, BME280 and DS3231 (all share I2C) | SDA to 8, SCL to 9 |
| Soil moisture probe, analog out | 4 |
| Pump relay, input | 7 (the relay is active HIGH) |

## Setup (once)

**1. Install PlatformIO.** Pick one:

- **VS Code:** install the **PlatformIO IDE** extension, then open `monitoring/firmware` as
  the folder (File → Open Folder). PlatformIO only finds the project when that folder is the
  one you opened. VS Code offers the extension by itself when you open the folder.
- **Zed or the terminal:** install [uv](https://docs.astral.sh/uv/getting-started/installation/),
  then run

  ```
  uv tool install platformio
  ```

  Open a new terminal afterwards so `pio` is found.

On Linux, also run `sudo usermod -aG dialout $USER` and log out and back in, so you can
reach the ESP32's USB port.

**2. Make your `secrets.h` file.** In `monitoring/firmware/include/`, copy
`secrets.h.example`, name the copy `secrets.h`, and fill it in:

```c
#define WIFI_SSID "NUwave"
#define WIFI_USERNAME "your NUwave username"
#define WIFI_PASSWORD "your NUwave password"
#define API_URL "http://LAPTOP_IP:8000/api/monitoring/readings"
#define DEVICE_TOKEN "abd_..."
```

- For home WiFi or a phone hotspot, leave `WIFI_USERNAME` as `""`. Don't delete the line.
- These are C strings: if your password has a `"` or `\` in it, write it as `\"` or `\\`.
- The ESP32 only sees 2.4 GHz networks. If your hotspot is 5 GHz only, turn on its
  compatibility / 2.4 GHz mode.
- `API_URL` is where the ESP32 sends its readings: the laptop running the backend
  (below). Replace `LAPTOP_IP` with that laptop's address:
  - Windows: run `ipconfig`, use the **IPv4 Address** under **Wi-Fi**
  - Mac: run `ipconfig getifaddr en0`
  - Linux: run `hostname -I`, use the first one (skip any starting with `100.`)

  The laptop has to be on the same WiFi as the ESP32. Its address can change when it
  reconnects, so check it again if uploads start failing. If you only want to see the
  readings in the terminal, leave the placeholder in; uploads will just fail.

- `DEVICE_TOKEN` tells the backend which Caretaker this is and which garden its readings
  belong to. Get one on the dashboard's Settings page (as the garden's owner, **Pair a
  device**) or in `app/backend` with `uv run issue_device_token.py <garden_id> <device_id>`
  (for example `uv run issue_device_token.py 1 caretaker-1`); it's shown only once. Pairing it
  again gives a new token and the old one stops working. With the local seed you can use
  `abd_local_caretaker`.

`secrets.h` never gets uploaded to GitHub. If it's missing or a value is empty, the build
stops and says which.

**3. (Zed only) Code completion.** Zed uses clangd for C++. Generate the file it reads by
running the `firmware: refresh code completion` task, or this from `monitoring/firmware`:

```
pio run -t compiledb
```

Run it again after adding a library. Then add this to your Zed settings (`zed: open settings`)
so clangd understands the ESP32 compiler:

```json
"lsp": {
  "clangd": {
    "binary": {
      "arguments": ["--query-driver=**/xtensa-esp32s3-elf-*"]
    }
  }
}
```

## Running

**1. Start the backend** and leave it running. It needs the local Supabase stack and its
`.env` first (see "Running" in `app/backend/README.md`):

```
cd app/backend
uv run fastapi dev main.py --host 0.0.0.0
```

`--host 0.0.0.0` lets the ESP32 reach it; without it the backend only accepts requests
from the laptop itself. If Windows asks about the firewall, click Allow and check both
boxes.

To see the readings, start the web app too (`cd app/frontend && pnpm dev`), sign in and
open http://localhost:3000/sensors with the Caretaker's garden chosen. The ESP32's own
output (step 2) also prints each reading's JSON.

**2. Plug in the ESP32, then build, upload and watch its output:**

- **VS Code:** click **Upload and Monitor** in the PlatformIO sidebar (the alien-head icon).
- **Zed:** command palette → `task: spawn` → `firmware: upload + monitor`.
- **Terminal:**

  ```
  cd monitoring/firmware
  pio run -t upload -t monitor
  ```

The first time takes 5–10 minutes while PlatformIO downloads the ESP32 tools. After that
it's about 15 seconds. Press `Ctrl+C` to stop watching.

You should see `Connected`, then a reading about every second with `HTTP Response: 201`.

The ESP32 keeps the code after you unplug it, so it'll run from any USB charger. You only
need to upload again if you change the code or `secrets.h`.

## Soil moisture and the pump

The backend takes these next to the BME280 and AS7341 values (`Measurements` in
`app/backend/routers/monitoring.py`). All of them are optional, and so are the BME280 and
AS7341 values: a board with a sensor missing or failing leaves its values out, and the
rest still get saved.

| Field | What |
| --- | --- |
| `soil_moisture_pct` | Soil probe, 0-100, calibrated from dry and wet raw values |
| `light_lux` | Light as one number, if the AS7341 counts get converted |
| `pump` | `true` if this Caretaker drives a pump |
| `measured_at` | Its own clock, ISO 8601 with the UTC offset (for quiet hours and runs a day) |

With `pump: true`, the reply to each reading (still `201`) has `water_seconds`: run the
pump that long now, 0 most of the time. In the dashboard, pick this board as the bed's
Caretaker (Edit bed) so its soil readings and pump belong to that bed; the backend knows
the board by its `DEVICE_TOKEN`, so any `device_id` in the JSON is ignored. `sim/src/sim/caretaker.py`
is a working example of the whole exchange.

The firmware sends `soil_moisture_pct` and `pump: true`, but not `measured_at`, so the
backend goes by its own clock in the garden's timezone. It leaves `soil_moisture_pct` out
when the probe reads as unplugged or shorted. The pump runs on a timer, so readings keep
going while it waters. One run is never longer than `PUMP_MAX_SECONDS` (120).

The backend only waters a bed when two things are set in the dashboard: this board is the
bed's Caretaker (Edit bed), and Auto watering is on for the bed (Schedule). The Water
button works whenever the board is the bed's Caretaker and has sent a reading in the last
30 s. Each run lasts the bed's watering time, set on the Schedule page (1 s at the least,
40 s for a new bed), or for the seconds typed next to the Water button. Set it to suit the
pump.

**Calibrating the probe.** Each reading prints a line like `Soil: raw 1850, 45.0%`. Hold the
probe in dry air and note the raw value, then hold it in a glass of water and note that
one. Put them in `SOIL_DRY_RAW` and `SOIL_WET_RAW` in `include/caretaker.h`, then upload
again.

**Without the backend.** If the backend hasn't answered for 5 minutes, whether because
WiFi is down, the laptop is off or the token is wrong, the ESP32 waters on its own, but
only inside a watering window (6:00–9:00 and 18:00–21:00 local time):

1. When the soil is below 30%, it runs the pump for a 2 s pulse.
2. It waits 10 s for the water to soak in, then checks again. It keeps pulsing until the
   soil reaches 70%.
3. After 5 pulses with the soil still below 70%, it stops. That usually means the pump or
   the water supply is broken. It's locked out until the next window.
4. A soil sensor error also locks it out until the next window.

All of these numbers are in `caretaker.h`. It goes back to the backend's decisions as soon
as a reading gets a `201` again. The backend doesn't hear about these runs, so they don't
show up in Activity.

The windows go by the DS3231. It keeps UTC, and `GARDEN_TZ` in `caretaker.h` turns that
into local time. The ESP32 sets the DS3231 from the internet (NTP) whenever it has WiFi.
If the DS3231 has lost its time and there's no WiFi, the ESP32 uses the time the firmware
was built. A DS3231 set by the old `soilmoisture_RTC.ino` sketch holds local time instead
of UTC, so it's a few hours off until the first time the board connects to WiFi.

## Versions

`platformio.ini` pins the ESP32 platform and every library to an exact version, so every
laptop builds the same firmware. To upgrade, run `pio pkg outdated`, bump the versions
there, and check that it still builds and runs.

## If something's wrong

| Problem | Try |
| --- | --- |
| `include/secrets.h is missing` | Copy `include/secrets.h.example` to `include/secrets.h` |
| `... is empty in include/secrets.h` | Fill in that value |
| `AS7341 not detected!` or `BME280 not detected!` | Check the sensor wires (SDA to pin 8, SCL to pin 9). The board keeps running without that sensor, and the dashboard shows – for its values |
| `DS3231 not detected!` | Check its wires. Everything works except watering without the backend, until NTP sets the clock over WiFi |
| `...but the clock isn't set.` | No DS3231 and no NTP time yet. Watering without the backend needs one of them |
| `Soil sensor error!` | The probe reads as unplugged or shorted. Check its wire to pin 4. Until it's fixed, readings go without soil moisture and the board won't water on its own |
| Soil always 0% or 100% | Calibrate the probe (see "Soil moisture and the pump") |
| The pump never runs | Check the bed's Caretaker (Edit bed) and that Auto watering is on (Schedule). Or try the Water button |
| The pump runs when it shouldn't | Check the relay wiring. The firmware expects an active-HIGH relay; for active-LOW, swap `RELAY_ON` and `RELAY_OFF` in `caretaker.h` |
| `SAFETY: 5 pulses and the soil is still below 70%` | Offline watering gave up for this window. Check the pump, the tubing and the water |
| `Failed, status 5` over and over | Wrong WiFi login. Check `secrets.h` and upload again |
| `Disconnected, reason 201` | Network not found. Check `WIFI_SSID`, and that it's 2.4 GHz |
| `Connection error` | Check `API_URL` and that the backend is running with `--host 0.0.0.0`. If still stuck, put both on a phone hotspot |
| `HTTP Response: 401` | The backend doesn't know `DEVICE_TOKEN`. Get a new one and upload again |
| `HTTP Response: 422` | The firmware's JSON doesn't match the `Measurements` model in `app/backend/routers/monitoring.py`. Update one to match the other |
| `could not open port` | Close anything else using the ESP32, like Arduino IDE or another serial monitor |
| Can't find the ESP32 | Try a different USB cable. Some only charge |
| `pio: command not found` | Open a new terminal after `uv tool install platformio` |
| Zed shows errors on every line | Run `pio run -t compiledb` and check the Zed setting in Setup step 3 |
