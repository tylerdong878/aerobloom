# app/frontend

The AeroBloom dashboard: Next.js 16 (App Router), Tailwind 4, shadcn/ui (base-nova) and
Recharts. Design source: the AeroBloom design canvas and its build guide.

## Running

```bash
pnpm install
pnpm dev            # http://localhost:3000
pnpm dev:phone      # HTTPS on the LAN, needed for the /camera page on a phone
```

The app has two modes, switched with **Live / Demo** in the header:

- **Live** (the default) shows only real data from the FastAPI backend. Anything the backend
  doesn't provide yet shows "Not connected yet" instead of made-up numbers.
- **Demo** runs a simulated garden (`lib/mock.ts`): a mission in progress, the pump and the
  live channel, so every screen works with no hardware. A banner says so on every page.

The choice is remembered per browser. Adding `?demo=1` (or `?demo=0`) to any URL also sets
it, handy for a bookmark on the demo laptop. To change the default, or where the backend
lives, create `.env.local`:

```bash
NEXT_PUBLIC_DEFAULT_MODE=demo                   # only if this machine should start in demo
NEXT_PUBLIC_BACKEND_URL=http://localhost:8000   # for /ws and /video, which skip the Next.js proxy
```

REST calls go to `/api/...` and are proxied to FastAPI by `next.config.ts`.

## Screens

| Route | What it shows |
| --- | --- |
| `/` | Garden map with live drone position, selected bed (`?bed=3`), live camera, activity, irrigation node |
| `/mission` | Camera with HUD, telemetry, flight plan, pause / return home / land, flight log |
| `/beds`, `/beds/[id]` | Bed list and flight photo import; moisture and stress chart, auto watering settings, inspection photos with plant outlines (add one from a phone), watering history |
| `/schedule` | Weekly watering grid, smart vs fixed mode, rules, inspection flights |
| `/history` | Filterable event log (`?type=`), paging, CSV export |
| `/monitoring`, `/camera` | Raw Caretaker readings; live SAM 3 plant detection from a phone camera |

Under 768 px the top nav becomes a bottom tab bar.

## Layout

```text
app/                 pages; each data page is page.tsx + a client *-view.tsx
components/          common.tsx (panels, pills, states), garden/, mission/, bed/, schedule/, nav/
lib/api.ts           every REST call; demo mode answers from lib/mock.ts
lib/mode.ts          the Live / Demo switch
lib/socket.tsx       LiveProvider: the /ws channel (or the simulator), useLive()
lib/mock.ts          the simulated garden
lib/types.ts         shapes shared by the API, /ws and the mocks
lib/status.ts        the one rule for healthy / watch / needs water
lib/client/          generated FastAPI client (pnpm api:generate)
```

Colors are Tailwind tokens defined in `app/globals.css` (`bg-surface`, `text-ink-muted`,
`bg-ok-soft` and so on); components never use hex values. Live numbers use `font-mono`.

## Backend contract

The frontend is built against these. Shapes are in `lib/types.ts`.

| Endpoint | Status |
| --- | --- |
| `GET/POST /api/beds`, `GET/PATCH/DELETE /api/beds/{id}` | Done |
| `GET /api/beds/{id}/readings`, `/inspections`, `/watering` | Done. Air comes from the Caretaker; moisture is null until soil sensors exist |
| `POST /api/beds/{id}/inspections`, `DELETE /api/inspections/{id}`, `GET /api/processing/status` | Done. Photos go through SAM 3 on the backend; needs the Hugging Face setup in `app/backend/README.md` |
| `GET /api/summary`, `GET/PUT /api/schedule`, `GET /api/events`, `/api/events.csv` | Done |
| WebSocket `/ws` | Pushes `node` messages from the Caretaker. Drone messages (`telemetry`, `mission`, `detection`, `log`) wait on the ROS 2 bridge |
| `GET /api/missions/current`, `POST /api/missions`, `POST /api/missions/{id}/command` | Answer "bridge not running" until the ROS 2 bridge exists |
| `POST /api/water` | Answers "no pump connected" until the ESP32 drives a pump |
| MJPEG `/video` | To build, with the bridge |

## Checks

```bash
pnpm exec tsc --noEmit
pnpm lint
pnpm build
```

After changing a backend route or model, regenerate the client with the backend running:
`pnpm api:generate`.
