# app/backend

FastAPI server for the dashboard.

| Router | What it does |
| --- | --- |
| `monitoring.py` | Readings from the Caretaker ESP32 |
| `garden.py` | Beds (add, edit, delete), their sensor history, watering, the dashboard summary |
| `inspections.py` | Inspection photos: SAM 3 finds the plants, the photo is kept with their outlines |
| `drone.py` | The drone camera: the bridge streams in over a WebSocket, the dashboard watches it as MJPEG |
| `schedule.py` | Watering mode, rules and inspection flights |
| `activity.py` | The history log and its CSV export |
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

### Simulator

```
AEROBLOOM_SIM=1 uv run fastapi dev main.py
```

runs the dashboard on the drone simulator's garden: `sim.db` and `media-sim/` instead, so
nothing simulated mixes with real data, the sim's five beds are added on first start
(`sim_garden.py`), and the dashboard shows a Simulation badge. Like the real garden, the
backend only knows what the sim Caretakers' sensors read; the sim's weather, season and
time are set in the sim. The whole setup is in `sim/README.md`. Fly them with the drone
stack on the sim, `ros2 launch aerobloom_sim sim.launch.py` (see "Simulator" in
`drone/ros2_ws/README.md`). Delete `sim.db` and `media-sim/` to start the garden over.

## Scheduled flights

`flights.py` flies the schedule's inspection flights (`GET/PUT /api/schedule`) by the
backend's clock. At a flight's time the drone inspects the beds one after another, in
garden order: every bed (scope `all`) or only the ones the dashboard shows as Watch or
Needs water (`flagged`: soil below its threshold + 5 %). Each bed is a normal inspection
mission; the next starts 15 s after one lands, so its photos upload first. Cancelling
stops the rest. A flight that can't go (the drone isn't connected or is already flying, or
no bed is flagged) is skipped and noted in the history, never made up later; a backend
restarted within 10 minutes of a flight's time still flies it, once.

## Watering

A bed's `sensor_id` is the `device_id` of the Caretaker in it: its soil moisture and light
show on the bed. A Caretaker with a pump sends `"pump": true`, and the reply to its
reading carries `water_seconds`, how long to run the pump now (0 most of the time).
`watering.py` decides: `POST /api/water` by hand, or for beds with `auto_water` the
schedule's smart mode (soil below the bed's threshold) or fixed mode (set time and days),
both within quiet hours and max runs a day by the Caretaker's own clock (`measured_at`).
Runs go in `watering_runs` with the moisture before and after, and in the history with
dry alerts.

## Inspection photos

`POST /api/beds/{id}/inspections` takes a photo, runs SAM 3 from the `processing` package
on it, and stores the plant outlines (see `processing/README.md`). The
dashboard sends a photo for the selected bed. From the command line:

```
curl -F image=@bed_1.jpg http://localhost:8000/api/beds/1/inspections
```

SAM 3's weights are gated. Once per machine, accept the licence at
https://huggingface.co/facebook/sam3, then run `uv run hf auth login` here with a read
token. The first photo downloads about 3.5 GB; after a restart the first photo waits for
the model to load. On Linux the default PyTorch build uses an NVIDIA GPU if there is one;
otherwise SAM 3 runs on the CPU, which is slower. `GET /api/processing/status` says which.

## Drone camera

A drone bridge on the laptop joined to the Tello's Wi-Fi connects to `/api/drone/ws`. It
sends each camera frame as a JPEG (binary message) and `{"battery_pct", "height_cm",
"flight_time_s"}` as JSON text about once a second. The bridge is the ROS node
`aerobloom_bridge/dashboard_bridge` (`drone/ros2_ws`), started by the camera launch. The dashboard polls
`GET /api/drone/status`, plays `GET /api/drone/stream` (MJPEG) in an `<img>`, and
`POST /api/drone/photo` runs the current frame through SAM 3 as an inspection of a bed.
Nothing is stored except those photos. One bridge at a time; a second is refused.

The same socket sends the drone on inspection flights. `POST /api/drone/inspect` with a
`bed_id` sends `{"inspect": {"bed_id"}}` to the bridge, which runs the drone's inspector on
each plant `tag_roles.yaml` puts in that bed and answers with `{"mission": ...}` as it goes
(state, progress, then success or the error); `GET /api/drone/status` has it as
`mission`, and `POST /api/drone/cancel` stops the flight. Finished flights go in the
history. The photos arrive afterwards, uploaded by the drone's `video_uploader` to the
bed's inspections.

The Tello's Wi-Fi has no internet or LAN, so either run the backend on the same laptop as
the bridge (the default, `localhost`), give that laptop a second network adapter, or put
a Tello EDU on your router with its `ap` command. For the last two, start the backend
with `--host 0.0.0.0` and point the bridge at this machine's address.

## Checks

```
uv run ruff check .
uv run basedpyright
```

After changing a route or model, regenerate the frontend's API client: with the backend
running, run `pnpm api:generate` in `app/frontend`.
