# app/backend

FastAPI server for the dashboard.

| Router | What it does |
| --- | --- |
| `gardens.py` | The gardens you're in, starting one, renaming it, and its members (add by email, change roles, remove or leave; a garden always keeps an owner) |
| `monitoring.py` | Readings from the Caretaker ESP32, and pairing devices with a garden or revoking their tokens |
| `garden.py` | Beds (add, edit, delete), their sensor history, watering, the dashboard summary |
| `inspections.py` | Inspection photos: SAM 3 finds the plants, the bed's plant type's analyses measure them, and the photo is kept with the results |
| `plants.py` | The plant types a bed can grow, with the analyses each one's photos get |
| `drone.py` | The drone camera: the bridge streams in over a WebSocket, the dashboard watches it as MJPEG. Also inspection flights and their list |
| `schedule.py` | Watering mode, rules and inspection flights |
| `activity.py` | The history log and its CSV export |
| `processing.py` | Analysing an uploaded frame without saving it, and whether SAM 3 is ready |

## Running

The data lives in Supabase (see `app/supabase/README.md`). Start the local stack first, from
`app/`, with `supabase start`. Then, once, copy `.env.example` to `.env` and fill in
`SUPABASE_SECRET_KEY` (`supabase status -o env` prints it). Then:

```
uv run fastapi dev main.py --host 0.0.0.0
```

`--host 0.0.0.0` lets the ESP32 reach it over WiFi; leave it off if you only need the web
app on this laptop. API docs are at http://localhost:8000/docs.

| Module | What it does |
| --- | --- |
| `config.py` | Settings from `.env`; the defaults are the local stack |
| `database.py` | The Postgres connection pool. `connect(user)` runs a transaction as that user, so row-level security limits it to their gardens; `connect()` runs as the backend, for the ESP32 and the drone bridge |
| `auth.py` | `CurrentUser`: checks the Supabase access token the dashboard sends as `Authorization: Bearer` |
| `devices.py` | Device tokens for the ESP32 and the drone's ground station: `Caretaker`, `Drone`, `issue_token` |
| `issue_device_token.py` | Pairs a device with a garden and prints its token |
| `storage.py` | Photos in the `media` bucket, and the signed URLs the API hands out for them |

Every route needs a signed-in user, except the ones devices call, which need that device's
token (below). Routes for the whole garden sit under `/api/gardens/{id}/`; routes for one bed or inspection
(`/api/beds/{id}`, `/api/inspections/{id}`) answer 404 unless it's in one of your gardens.
Only a garden's owner changes its schedule or pairs devices.

The old `monitoring.db` and `media/` folder from the SQLite version aren't used any more.

## Devices

The Caretaker ESP32 and the drone's ground station each have a token of their own, sent as
`Authorization: Bearer abd_...`. A token belongs to one device in one garden; the backend
keeps only its SHA-256 hash (`devices.token_hash`). Pair a device and get its token with:

```bash
uv run issue_device_token.py 1 caretaker-1                  # garden 1's Caretaker
uv run issue_device_token.py 1 ground-station --kind drone  # garden 1's drone laptop
```

or, as the garden's owner, from the dashboard's Settings page (`POST /api/gardens/{id}/devices`,
`{"device_id": "caretaker-1", "kind": "caretaker"}`). The token is shown only once. Pairing a
device again gives it a new token and the old one stops working, which is how you shut out
a lost or leaked one. Revoking it (`DELETE /api/gardens/{id}/devices/{device_id}/token`)
stops its token working without a new one; the device keeps its history and beds until it's
paired again. The local seed's devices use `abd_local_caretaker` and `abd_local_drone`.

What each kind can do:

| Device | Calls |
| --- | --- |
| Caretaker | `POST /api/monitoring/readings`: the reading goes to its garden, under its id |
| Drone | `/api/drone/ws` (the camera bridge and inspection flights) and `POST /api/beds/{id}/inspections` for its garden's beds |

Device requests run as the backend, past row-level security, so each of these routes keeps
to the device's garden itself.

### Simulator

```bash
uv run seed_sim_garden.py owner@aerobloom.local   # your sign-in email
```

makes a garden called Simulation for that user, with the drone simulator's five beds
(tags 20-24, waypoints `plant_1` to `plant_5`), a simulated Caretaker in each and a
simulated drone, and writes their tokens and the beds' ids to `sim/garden.json`
(gitignored). The sim's Caretakers and `ros2 launch aerobloom_sim sim.launch.py` read it, so
the sim signs in like the real devices and the drone flies to the dashboard's beds (see
`sim/README.md` and "Simulator" in `drone/ros2_ws/README.md`). The dashboard shows a
Simulation badge while the drone is the sim's. Running it again keeps the garden and gives
the devices new tokens; restart the sim after.

## Scheduled flights

`flights.py` flies each garden's inspection flights (Schedule page, `flight_schedules`) in
the garden's time zone. At a flight's time the garden's drone inspects the beds one after
another, in garden-map order: every bed (scope `all`) or only the ones the dashboard shows
as Watch or Needs water (`flagged`: soil below its threshold + 5 %). Each bed is one
inspection, a row in `flights`; the next starts 15 s after one lands, so its last photos
finish uploading, and they're linked to that flight. Cancelling stops the rest. A flight that can't go
(the drone isn't connected or is already flying, or no bed is flagged) is skipped and noted
in the history, never made up later; a backend restarted within 10 minutes of a flight's
time still flies it, once (`flight_schedules.last_flown_on`). One drone bridge connects at a
time, across all gardens.

## Watering

A bed's `device_id` is the Caretaker in it, one paired with its garden: its soil moisture
goes in `soil_readings` for the bed. A Caretaker with a pump sends `"pump": true`, and the
reply to its reading carries `water_seconds`, how long to run the pump now (0 most of the
time). `watering.py` decides: `POST /api/water` by hand, or for beds with `auto_water` the
schedule's smart mode (soil below the bed's threshold) or fixed mode (set time and days),
both within quiet hours and max runs a day (each can be turned off) by the Caretaker's own clock (`measured_at`; the
ESP32 sends none, so for it the backend's clock in the garden's time zone), and a minute
apart. Each watering is a `device_commands` row: pending until the next reply carries it,
then done once the pump has had time to finish, when the next reading becomes the run's
`moisture_after` in `watering_runs`. A command the Caretaker doesn't pick up in
10 minutes is dropped and noted. Dry soil alerts once per dry spell (`beds.dry_since`).
If the Caretaker can't reach the backend for 5 minutes, it waters dry soil on its own, in
pulses within its morning and evening windows (see "Soil moisture and the pump" in
`monitoring/README.md`).

## Inspection photos

`POST /api/beds/{id}/inspections` takes a photo, finds the plants with SAM 3 and runs the
analyses for the bed's plant type (`beds.plant`), all from the `processing` package. The
photo goes to Supabase Storage; the plant outlines and each analysis's results
(`inspections.analyses`) go in the database. See `processing/README.md` for the plant types
and analyses. Photos only come from the drone: its ground station uploads them here during
the flight, as each one is taken, with the drone's device token, and `POST /api/drone/photo`
(below) inspects the live camera's frame. People can't upload their own. To try it from the
command line, use the local seed's drone token:

```
curl -H "Authorization: Bearer abd_local_drone" -F image=@bed_1.jpg http://localhost:8000/api/beds/1/inspections
```

A photo with no plant found is refused. For a demo with fruit props and no plant (a tomato on
a box of soil), set `AEROBLOOM_DEMO_PROPS=1` in `.env`: for a plant type with fruit, a photo
is then kept when its fruit is found, and fruit counts anywhere in the photo, not only on a
plant. Leave it off otherwise.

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
`GET /api/drone/status?garden_id=…`, plays `GET /api/drone/stream?access_token=…&garden_id=…` (MJPEG) in an `<img>`, and
`POST /api/drone/photo` runs the current frame through SAM 3 as an inspection of a bed.
Nothing is stored except those photos. One bridge at a time; a second is refused. The
bridge signs in with a drone token, so the camera only shows under that garden (the dashboard
sends the garden it's showing), for its members, and takes photos only of its beds.

The same socket sends the drone on inspection flights. `POST /api/drone/inspect` with a
`bed_id` sends `{"inspect": {"bed_id"}}` to the bridge, which runs the drone's inspector on
each plant `tag_roles.yaml` puts in that bed and answers with `{"mission": ...}` as it goes
(state, progress, then success or the error); `GET /api/drone/status` has it as
`mission`, and `POST /api/drone/cancel` stops the flight. Finished flights go in the
history. The photos arrive during the flight, uploaded by the drone's `video_uploader` to
the bed's inspections as each one is taken.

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
