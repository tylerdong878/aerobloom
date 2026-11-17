# app/frontend

The AeroBloom dashboard: Next.js 16 (App Router), Tailwind 4, shadcn/ui (base-nova) and
Recharts.

## Running

```bash
pnpm install
pnpm dev            # http://localhost:3000
pnpm dev:phone      # HTTPS on the LAN, needed for the /camera page on a phone
```

Everything on screen is real data from the FastAPI backend. Hardware that isn't wired up
yet (drone, pump, soil probe) shows "not connected" instead of made-up numbers. With the
backend in sim mode (`AEROBLOOM_SIM=1`, see `sim/README.md`) it all runs on the simulated
garden, with a Simulation panel for its clock and weather. REST calls
go to `/api/...` and are proxied to FastAPI by `next.config.ts`; set `BACKEND_URL` if the
backend isn't on `http://localhost:8000`.

## Screens

| Route | What it shows |
| --- | --- |
| `/` | Garden map (add, edit, delete beds), the selected bed's last inspection and the Caretaker's air and light readings, inspection photos with SAM 3 plant outlines (add one from a phone or laptop), the watering schedule, recent activity |
| `/monitoring`, `/camera` | Raw Caretaker readings; live SAM 3 plant detection from a phone camera |

## Layout

```text
app/page.tsx         the dashboard
app/dashboard/       its parts: garden map, plant panel, inspection photo, bed form, watering schedule
lib/api.ts           every REST call the dashboard makes
lib/use-latest-reading.ts  polls the Caretaker's latest reading (shared with /monitoring)
lib/types.ts         shapes the API returns
lib/client/          generated FastAPI client (pnpm api:generate)
```

Styling is plain shadcn/ui with its neutral theme (`app/globals.css`).

## Backend contract

| Endpoint | Status |
| --- | --- |
| `GET/POST /api/beds`, `PATCH/DELETE /api/beds/{id}` | Done |
| `GET/POST /api/beds/{id}/inspections`, `DELETE /api/inspections/{id}` | Done. Photos go through SAM 3 on the backend; needs the Hugging Face setup in `app/backend/README.md` |
| `GET/PUT /api/schedule`, `GET /api/events` | Done. Smart and fixed watering run for beds with auto water and a pump Caretaker; inspection flight times are saved but not flown yet |
| `GET /api/monitoring/readings/latest` | Done. BME280 and AS7341 readings from the Caretaker |
| `GET /api/drone/status`, `POST /api/drone/inspect`, `POST /api/drone/cancel` | Done. The live drone camera, and "Fly to Bed N and inspect" with its progress; needs the drone bridge |
| `POST /api/water` | Done. Runs the bed's pump through its Caretaker (`sensor_id`); "Pump not connected" without one |
| `GET /api/sim`, `PUT /api/sim/controls` | Done. The simulated garden's clock, weather and controls, in sim mode |

## Checks

```bash
pnpm exec tsc --noEmit
pnpm lint
pnpm build
```

After changing a backend route or model, regenerate the client with the backend running:
`pnpm api:generate`.
