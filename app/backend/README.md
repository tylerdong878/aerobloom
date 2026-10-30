# app/backend

FastAPI server for the dashboard: plant health analysis (`routers/processing.py`) and
sensor readings from the Caretaker ESP32 (`routers/monitoring.py`).

## Running

```
uv run fastapi dev main.py --host 0.0.0.0
```

`--host 0.0.0.0` lets the ESP32 reach it over WiFi; leave it off if you only need the web
app on this laptop. API docs are at http://localhost:8000/docs.

Sensor readings are stored in `monitoring.db` (SQLite, not committed). Set `MONITORING_DB`
to use a different file.

## Checks

```
uv run ruff check .
uv run basedpyright
```

After changing a route or model, regenerate the frontend's API client: with the backend
running, run `pnpm api:generate` in `app/frontend`.
