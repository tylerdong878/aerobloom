# monitoring/

ESP32-S3 firmware, sensor drivers, and pump control. The Caretaker.

## Firmware

`firmware/` is a PlatformIO project for the ESP32-S3. It reads the AS7341 light sensor
and BME280 (I2C on SDA 8 / SCL 9) every 5 seconds and POSTs the readings as JSON to the
backend. WiFi lives in `firmware/lib/wifi_connect/`; any code in the project can call
`connectWiFi()`.

```
cd monitoring/firmware
cp .env.example .env     # WiFi login and backend URL
./flash.sh               # build, flash, open serial monitor (default /dev/ttyACM0)
```

`.env` is gitignored. With `WIFI_USERNAME` set it joins a WPA2-Enterprise network like
NUwave; leave it empty for home WiFi or a phone hotspot. The credentials get compiled into
the firmware, so don't hand a flashed board to anyone else. The server certificate is not
verified.

## Backend

`backend/receiver.py` is a Flask server that stores readings in SQLite and serves a
dashboard at `http://localhost:5055`.

```
cd monitoring/backend
pip install -r requirements.txt
python receiver.py
```

Point `API_URL` in the firmware `.env` at this machine's IP. NUwave may block devices from
reaching each other, in which case run the backend on a phone hotspot both devices share.
