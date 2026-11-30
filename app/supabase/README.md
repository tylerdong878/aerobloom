# app/supabase

The database, file storage and sign-in for the dashboard, on [Supabase](https://supabase.com).
The FastAPI backend (`app/backend`) still runs SAM 3, the drone link and the ESP32 endpoint;
it reads and writes here.

## What's stored

| Area | Tables |
| --- | --- |
| People | `profiles`, `gardens`, `garden_members` (owner or member) |
| Layout | `beds` (with their waypoint and ArUco marker) |
| Caretaker | `devices`, `readings` (air and light), `soil_readings` (per bed), `device_commands` (pump queue) |
| Drone | `flights`, `media` (every file in storage), `inspections` (what SAM 3 found) |
| Watering | `watering_runs`, `watering_settings`, `flight_schedules` |
| History | `events` |

Files go in the private `media` bucket, under the garden's id:

```
<garden_id>/flights/<flight_id>/flight.mp4              the whole flight
<garden_id>/flights/<flight_id>/bed-<bed_id>/<uuid>.jpg  clips and photos at the marker
<garden_id>/beds/<bed_id>/<uuid>.jpg                    inspection photos, as SAM 3 analysed them
```

Row-level security limits every table to the members of its garden, and only owners change
membership and schedules. The backend writes readings and uploads with the service
role.

## Running locally

Needs Docker running and the [Supabase CLI](https://supabase.com/docs/guides/local-development/cli/getting-started)
(`brew install supabase/tap/supabase`). From `app/`:

```
supabase start
```

On Fedora it runs on Podman instead of Docker: see step 2 of "Checklist for a real
inspection" in `drone/ros2_ws/README.md`.

The first start downloads the images. It prints the API URL and keys; Studio, where you
can browse and edit every table, is at http://localhost:54323. `supabase stop` shuts it down.

`seed.sql` fills the local database with a week of sample data on every `supabase db reset`
(never on the hosted project). Sign in as `owner@aerobloom.local` or `member@aerobloom.local`,
password `password123`. Its Caretaker and drone ground station use the device tokens
`abd_local_caretaker` and `abd_local_drone`. The media rows have no files behind them, so
their images 404.

## Changing the schema

Never edit a migration that has been applied. Add a new one:

```
supabase migration new plantings       # creates migrations/<timestamp>_plantings.sql
supabase db reset                      # rebuilds the local database from all migrations
```

Files in `migrations/` run in the order of their timestamps. To apply new ones to the
hosted project, link it once with `supabase link --project-ref <ref>`, then run
`supabase db push`.
