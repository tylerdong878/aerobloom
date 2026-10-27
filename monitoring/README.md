# monitoring/

ESP32-S3 firmware, sensor drivers, and pump control. The Caretaker.

## Firmware

`firmware/` is a PlatformIO project for the ESP32-S3. Right now it just joins NUwave
(WPA2-Enterprise) and prints the IP.

```
cd monitoring/firmware
cp .env.example .env     # fill in your Northeastern username and password
./flash.sh               # build, flash, open serial monitor (default /dev/ttyACM0)
```

`.env` is gitignored. The credentials get compiled into the firmware, so don't hand a
flashed board to anyone else. The server certificate is not verified.
