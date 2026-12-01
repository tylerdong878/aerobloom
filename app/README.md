# app/

The web dashboard and everything behind it. The Manager.

| Folder | What it is |
| --- | --- |
| `supabase/` | The database, sign-in and photo storage: schema, migrations and the local seed |
| `backend/` | FastAPI: the API, SAM 3 photo analysis, watering, scheduled flights, and the devices' sign-in |
| `frontend/` | The Next.js dashboard |

One inspection through the whole app, from the button to the results on the bed's page:

![Fly to Bed 1 in the app, the backend tells the laptop, the drone flies, photos upload during the flight, SAM 3 analyses them, and the bed page shows the results](../docs/images/request-end-to-end.png)

## Running it all

Each folder's README has the details. In order, each in its own terminal from the repo
root, once each has its `.env` set up:

```bash
cd app && supabase start                                 # needs Docker, or Podman on Fedora
cd app/backend && uv run fastapi dev main.py --host 0.0.0.0
cd app/frontend && pnpm install && pnpm dev              # http://localhost:3000
```

Sign in as `owner@aerobloom.local`, password `password123` (the local seed's garden). The
Caretaker ESP32 posts its readings to the backend (`monitoring/README.md`), and the drone's
ground station connects to it with a device token (`drone/ros2_ws/README.md`, Dashboard).
To see it all with no hardware, run the simulator (`sim/README.md`).
