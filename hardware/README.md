# hardware/

Schematics, PCB files, and the bill of materials. Not code.

No schematics or PCB files are here yet. The Caretaker's wiring (which sensor goes on which
ESP32-S3 pin) is in `monitoring/README.md`.

## Bill of materials

What the team bought, tax and delivery included, from the weekly reports up to Nov 8, 2026.
Parts that were stolen and re-ordered were replaced for free, so they're counted once.

| Item | Cost |
| --- | --- |
| **Drone** | |
| DJI Tello drone | $242.70 |
| Drone batteries ×3 + charging hub | $84.86 |
| Panda WiFi 6E USB adapter (the laptop joins the Tello and the internet at once) | $31.86 |
| **Sensors** | |
| SHIHUANI 7-in-1 soil sensor | $43.02 |
| Bridge for the soil probe | $8.99 |
| Ambient light sensor | $11.30 |
| BME280 sensor modules (2-pack) | $13.68 |
| JSN-SR04T waterproof ultrasonic sensor | $13.99 |
| **Controller** | |
| ESP32-S3 DevKitC board | $10.31 |
| Real-time clock | $7.99 |
| Buck converter | $9.99 |
| MOSFET | $5.00 |
| Inline fuse holder | $8.00 |
| **Watering** | |
| 12 V peristaltic pump | $11.00 |
| Silicone tubing | $12.00 |
| Drip emitter | $10.00 |
| FastRack 5-gallon container | $25.22 |
| **Power** | |
| SOLPERK 20 W solar panel kit | $37.18 |
| 12 V 5 Ah LiFePO4 battery | $26.31 |
| **Total** | **$613.40 of the $700 budget** |

The 7-in-1 soil sensor never produced data, so the Caretaker reads an analog soil moisture
probe instead (`monitoring/README.md`). Anything bought after Nov 8 isn't listed yet.
