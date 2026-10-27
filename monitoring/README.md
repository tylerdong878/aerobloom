# monitoring/

ESP32-S3 firmware, sensor drivers, and pump control. The Caretaker.

The ESP32 reads the light sensor and the temperature/humidity sensor every 5 seconds and
sends the readings over WiFi to a laptop, which saves them and shows them on a web page.

- `firmware/` is the code that goes on the ESP32
- `backend/` is the code that runs on the laptop

## Setup (once)

**1. Install uv.** It downloads everything else the first time you run things.

Windows (PowerShell):
```
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Mac / Linux:
```
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Close the terminal and open a new one. On Linux, also run
`sudo usermod -aG dialout $USER` and log out and back in.

**2. Make your `.env` file** in `monitoring/firmware/`. Copy `.env.example`, name the
copy `.env`, and fill it in:

```
WIFI_SSID=NUwave
WIFI_USERNAME=your NUwave username
WIFI_PASSWORD=your NUwave password
API_URL=http://LAPTOP_IP:5055/api/readings
```

- For home WiFi or a phone hotspot, leave `WIFI_USERNAME` blank.
- `API_URL` is where the ESP32 sends its readings: the laptop running the laptop side
  (below). Replace `LAPTOP_IP` with that laptop's address:
  - Windows: run `ipconfig`, use the **IPv4 Address** under **Wi-Fi**
  - Mac: run `ipconfig getifaddr en0`
  - Linux: run `hostname -I`, use the first one (skip any starting with `100.`)

  The laptop has to be on the same WiFi as the ESP32. Its address can change when it
  reconnects, so check it again if uploads start failing. If you only want to see the
  readings in the terminal, leave the placeholder in; uploads will just fail.
- On Windows, make sure the file is called `.env` and not `.env.txt`.

`.env` never gets uploaded to GitHub.

## Running

**1. Start the laptop side** and leave it running:

```
cd monitoring/backend
uv run --no-project --with-requirements requirements.txt python receiver.py
```

If Windows asks about the firewall, click Allow and check both boxes.

Open http://localhost:5055 to see the readings.

**2. Plug in the ESP32** and in a second terminal run:

```
cd monitoring/firmware
uvx --from platformio pio run -t upload
uvx --from platformio pio device monitor
```

The first time takes 5–10 minutes. After that it's about 15 seconds. Press `Ctrl+C` to
stop watching.

You should see `Connected`, then a reading every 5 seconds with `HTTP Response: 201`.

The ESP32 keeps the code after you unplug it, so it'll run from any USB charger. You only
need to upload again if you change the code or `.env`.

## If something's wrong

| Problem | Try |
| --- | --- |
| `not detected!` | Check the sensor wires (SDA to pin 8, SCL to pin 9) |
| `Failed, status 5` over and over | Wrong WiFi login. Check `.env` and upload again |
| `Connection error` | Check `API_URL` and that the laptop side is running. If still stuck, put both on a phone hotspot |
| `could not open port` | Close anything else using the ESP32, like Arduino IDE |
| Can't find the ESP32 | Try a different USB cable. Some only charge |
| `missing .env` | Make sure you're in `monitoring/firmware` |
