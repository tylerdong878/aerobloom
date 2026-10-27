from pathlib import Path

Import("env")

env_file = Path(env.subst("$PROJECT_DIR")) / ".env"
if not env_file.exists():
    raise SystemExit(f"missing {env_file}, copy .env.example and fill it in")

values = {}
for line in env_file.read_text().splitlines():
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    key, val = line.split("=", 1)
    values[key.strip()] = val.strip().strip("'\"")

for key in ("WIFI_SSID", "WIFI_PASSWORD", "API_URL"):
    if not values.get(key):
        raise SystemExit(f"{key} not set in {env_file}")

for key in ("WIFI_SSID", "WIFI_USERNAME", "WIFI_PASSWORD", "API_URL"):
    env.Append(CPPDEFINES=[(key, env.StringifyMacro(values.get(key, "")))])
