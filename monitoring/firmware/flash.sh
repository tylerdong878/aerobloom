#!/usr/bin/env bash
# Build, flash, and open the serial monitor. Usage: ./flash.sh [port]
set -euo pipefail
cd "$(dirname "$0")"

port="${1:-/dev/ttyACM0}"
uvx --from platformio pio run -t upload --upload-port "$port"
uvx --from platformio pio device monitor --port "$port"
