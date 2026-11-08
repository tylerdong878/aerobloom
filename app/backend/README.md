# app/backend

FastAPI server for the dashboard.

| Router | What it does |
| --- | --- |
| `monitoring.py` | Readings from the Caretaker ESP32 |
| `garden.py` | Beds (add, edit, delete), their sensor history, watering, the dashboard summary |
| `inspections.py` | Inspection photos: SAM 3 finds the plants, each gets a stress score, the photo is kept |
| `schedule.py` | Watering mode, rules and inspection flights |
| `activity.py` | The history log and its CSV export |
| `drone.py` | Missions and the `/ws` live channel; drone parts wait on the ROS 2 bridge |
| `processing.py` | Plant detection on an uploaded frame (SAM 3), and whether the model is ready |

## Running

```
uv run fastapi dev main.py --host 0.0.0.0
```

`--host 0.0.0.0` lets the ESP32 reach it over WiFi; leave it off if you only need the web
app on this laptop. API docs are at http://localhost:8000/docs.

Everything is stored in `monitoring.db` (SQLite, not committed; tables are created at
startup in `database.py`). Set `MONITORING_DB` to use a different file. Inspection photos
go in `media/` (also not committed), or wherever `MEDIA_DIR` points.

## Inspection photos

`POST /api/beds/{id}/inspections` takes a photo, runs SAM 3 from the `processing` package
on it, and stores the plant outlines and stress score (see `processing/README.md`). The
dashboard sends photos from a bed's page or imports a whole mission folder from the Beds
page. From the command line:

```
curl -F image=@bed_1.jpg http://localhost:8000/api/beds/1/inspections
```

SAM 3's weights are gated. Once per machine, accept the licence at
https://huggingface.co/facebook/sam3, then run `uv run hf auth login` here with a read
token. The first photo downloads about 3.5 GB; after a restart the first photo waits for
the model to load. On Linux the default PyTorch build uses an NVIDIA GPU if there is one;
otherwise SAM 3 runs on the CPU, which is slower. `GET /api/processing/status` says which.

## Checks

```
uv run ruff check .
uv run basedpyright
```

After changing a route or model, regenerate the frontend's API client: with the backend
running, run `pnpm api:generate` in `app/frontend`.
