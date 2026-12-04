# app/frontend

The AeroBloom dashboard: Next.js 16 (App Router), Tailwind 4, shadcn/ui (base-nova) and
Recharts.

## Running

Once, copy `.env.example` to `.env.local` and fill in the Supabase publishable key
(`supabase status -o env` in `app/` prints it). Then:

```bash
pnpm install
pnpm dev            # http://localhost:3000
pnpm dev:phone      # the dashboard on a phone on the same Wi-Fi, over HTTPS
```

Everything on screen is real data from the FastAPI backend. Hardware that isn't connected
(no drone bridge running, a Caretaker without a pump or soil probe) shows "not connected"
instead of made-up numbers, and a sensor a Caretaker doesn't have shows a dash. REST calls
go to `/api/...` and are proxied to FastAPI by `next.config.ts`; set `BACKEND_URL` if the
backend isn't on `http://localhost:8000`.

Every page but `/login` needs a signed-in user (Supabase Auth, `lib/supabase.ts`). The
local seed has `owner@aerobloom.local` and `member@aerobloom.local`, password
`password123`. `components/session-provider.tsx` redirects to `/login` without a session,
loads your gardens and picks the one every page shows (`useSession()`); someone with no
garden yet gets the form to start one. API calls send the access token, and `/supabase/...`
is proxied to Supabase (`SUPABASE_URL`) the same way `/api` is, so sign-in and the signed
photo URLs also work from a phone.

## Screens

| Route | What it shows |
| --- | --- |
| `/login` | Sign in or create an account (the shadcn login-03 block) |
| `/` Overview | Three columns that fit the window on a desktop: the garden map (add, edit, delete beds) with watering the selected bed by hand for its pump time or the seconds typed in (1 to 120) once its Caretaker reports a pump, and the schedule in a line (opens Schedule); the bed's inspection photos with SAM 3 plant outlines, its soil moisture and the Caretaker's air and light readings; the drone camera, always shown (offline when the bridge isn't streaming), with flying to the bed, and recent activity |
| `/sensors` | The Caretaker's air and light over 1 h (where it opens, refreshed every 15 s to watch readings come in), 24 h, 7 days or 30 days: temperature and humidity (average with the low-to-high band), pressure, light, a spectrum heatmap, and a table view. `/monitoring` redirects here |
| `/beds/[id]?range=1h\|24h\|7d\|30d\|90d\|180d` | One bed over the range (30 days unless the link says): its inspection photos with plant outlines and a photo timeline, plants found per inspection (click a point to open its photo), soil moisture against its threshold with each watering marked, and a card per analysis of the bed's plant type (for tomatoes: canopy area, leaf colour and ripeness, with each tomato outlined in the photo by stage; cucumbers get a fruit count instead of ripeness). The cards are drawn from how the backend describes each analysis, so a new one needs no frontend change. The bed's name is a menu for switching beds or adding one. `/beds` opens the bed looked at last |
| `/schedule` | When to water (when soil is dry, or at set times on chosen days), quiet hours and runs a day, each bed's auto watering, threshold and pump time, inspection flights, and this week's waterings, done and planned. Saved together from a bar that shows while there are changes. Members change only the beds' watering |
| `/drone` | The garden's drone: live camera, flying to a bed to inspect it (with each step's progress), a photo from where it is, and its last 50 flights. Overview has the same camera card for the selected bed |
| `/activity` | The garden's whole history, newest first: inspections, watering, flights and alerts, filtered by type and bed, with a CSV download of what's shown |
| `/settings` | The garden's name and time zone; its members (owners add people by email, change roles and remove them; anyone can leave); its devices (owners pair one and see its token once, give it a new token, or revoke it); and whether SAM 3 is ready to analyse photos. Members see it all but change only their own membership |

Every page but `/login` sits in `app/(app)/`, whose layout adds the sidebar (from the
shadcn dashboard-01 block): the garden switcher, the pages, and the signed-in user. It
collapses to icons with Cmd/Ctrl+B and becomes a sheet on a phone. The pages are listed in
`components/app-nav.ts`.

## Layout

```text
app/(app)/           every page behind sign-in, under the sidebar layout
app/dashboard/       the Overview's parts: garden map, plant panel, inspection photo, drone camera, bed form, schedule summary
components/app-sidebar.tsx  the sidebar: garden-switcher, nav-main, nav-user (pages in app-nav.ts)
lib/client/          generated FastAPI client: every call and type (pnpm api:generate)
lib/client-config.ts how it calls: access token, no caching, ApiError messages
lib/supabase.ts      the Supabase client, for sign-in and the access token
components/session-provider.tsx  sign-in gate and the chosen garden (useSession)
lib/use-latest-reading.ts  polls the Caretaker's latest reading (shared with /sensors)
lib/use-drone.ts     polls the drone's status and flies it (shared with /drone)
```

Calls and types come only from `lib/client`, generated from the backend's OpenAPI schema.
After changing a backend route or model, run `pnpm api:generate` with the backend running,
and `tsc` points at anything that needs updating. Calls return `{ data }` or throw an
`ApiError`.

Styling is plain shadcn/ui with its neutral theme (`app/globals.css`). The sensor charts use
`--viz-series` and the `--viz-heat-1..7` ramp from the same file, checked for contrast and
colour-blind safety on both themes' cards. Analysis metrics are drawn in
`--viz-<analysis>-<metric>` (such as `--viz-ripeness-ripe`) where their colour means
something, and otherwise in the categorical `--viz-cat-1..8` by position (`lib/analyses.ts`);
all were validated the same way.

## Backend contract

| Endpoint | Status |
| --- | --- |
| `GET/POST /api/gardens`, `PATCH /api/gardens/{id}` | Done |
| `GET/POST /api/gardens/{id}/members`, `PATCH/DELETE /api/gardens/{id}/members/{user_id}` | Done. Settings' member list |
| `GET/POST /api/gardens/{id}/devices`, `DELETE /api/gardens/{id}/devices/{device_id}/token` | Done. Settings' devices: members see them, owners pair one (its token shows once) or revoke it |
| `GET /api/processing/status` | Done. Whether SAM 3 is ready, on Settings |
| `GET/POST /api/gardens/{id}/beds`, `GET/PATCH/DELETE /api/beds/{id}` | Done |
| `GET /api/beds/{id}/readings`, `GET /api/beds/{id}/watering` | Done. A bed's soil, air and light (`?days=` hourly; `?hours=1` by the minute, `?hours=24` every 15 minutes), and its waterings, for its page |
| `GET /api/gardens/{id}/summary` | Done. The next flight, for the Overview's schedule line |
| `GET /api/plants` | Done. The plant types for the bed form's picker, and the analyses each one's photos get |
| `GET /api/beds/{id}/inspections`, `DELETE /api/inspections/{id}` | Done. Photos come from the drone (its ground station posts them) and go through SAM 3 on the backend; needs the Hugging Face setup in `app/backend/README.md` |
| `GET/PUT /api/gardens/{id}/schedule`, `GET /api/gardens/{id}/events` and `events.csv` | Done. The backend runs it: watering (`watering.py`) and scheduled inspection flights (`flights.py`) |
| `GET /api/gardens/{id}/readings/latest` | Done. Soil moisture, BME280 and AS7341 readings from the Caretaker; values a board doesn't have are left out |
| `GET /api/gardens/{id}/readings?range=1h\|24h\|7d\|30d` | Done. Readings averaged into 1 min, 5 min, 1 h or 6 h stretches for the Sensors charts |
| `POST /api/water` | Done. The bed's Caretaker runs its pump for `seconds` (1 to 120) with its next reading; refused while it reports no pump |
| `GET /api/drone/status`, `POST /api/drone/inspect`, `POST /api/drone/cancel`, `GET /api/drone/flights` | Done. Inspection flights over the drone bridge, one row per bed in `flights` |
| `GET /api/drone/stream`, `POST /api/drone/photo` | Done. The live camera as MJPEG (signed in with `?access_token=`), and a photo of a bed from it through SAM 3 |

## Checks

```bash
pnpm exec tsc --noEmit
pnpm lint
pnpm build
```

After changing a backend route or model, regenerate the client with the backend running:
`pnpm api:generate`.
