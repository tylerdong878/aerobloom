# app/backend

FastAPI server for the dashboard.

| Router | What it does |
| --- | --- |
| `monitoring.py` | Readings from the Caretaker ESP32 |
| `garden.py` | Beds (add, edit, delete), their sensor history, inspections, watering, the dashboard summary |
| `schedule.py` | Watering mode, rules and inspection flights |
| `activity.py` | The history log and its CSV export |
| `drone.py` | Missions and the `/ws` live channel; drone parts wait on the ROS 2 bridge |
| `processing.py` | Plant detection on an uploaded frame (SAM 3) |

## Running

```
uv run fastapi dev main.py --host 0.0.0.0
```

`--host 0.0.0.0` lets the ESP32 reach it over WiFi; leave it off if you only need the web
app on this laptop. API docs are at http://localhost:8000/docs.

Everything is stored in `monitoring.db` (SQLite, not committed; tables are created at
startup in `database.py`). Set `MONITORING_DB` to use a different file.

## Checks

```
uv run ruff check .
uv run basedpyright
```

After changing a route or model, regenerate the frontend's API client: with the backend
running, run `pnpm api:generate` in `app/frontend`.
