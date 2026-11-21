-- Pump watering and drone inspection flights (from #11), on Postgres: app/backend/watering.py
-- waters through device_commands, and app/backend/routers/drone.py records each inspection
-- flight in flights.

-- What a Caretaker can send besides the air and light
alter table readings
    add column soil_moisture_pct real check (soil_moisture_pct between 0 and 100),
    add column light_lux real,
    add column pump boolean not null default false,
    -- The device's own clock, which quiet hours and runs a day go by (the sim's runs fast)
    add column measured_at timestamptz;

-- The Caretaker that measures a bed's soil and waters it, always one of the bed's garden
alter table beds
    add column device_id text,
    -- When the soil went below the threshold, so a dry spell alerts once
    add column dry_since timestamptz,
    add foreign key (device_id, garden_id) references devices (id, garden_id)
        on delete set null (device_id);
create index on beds (device_id);

alter table devices
    -- Its last reading that said it has a pump; a pump seen in the last 30 s can water
    add column pump_seen_at timestamptz,
    -- Made by seed_sim_garden.py for the simulator, so the dashboard can say so
    add column simulated boolean not null default false;
grant select (pump_seen_at, simulated) on devices to authenticated;

-- When the reply to a reading carried the command to the device
alter table device_commands add column sent_at timestamptz;

-- The Caretaker's date when it was asked for, for the runs-a-day rule
alter table watering_runs add column local_day date;

-- The garden's date it last flew (or was skipped), so it flies once a day
alter table flight_schedules add column last_flown_on date;

-- The scheduled flight a tour came from, null for one started from the dashboard
alter table flights add column schedule_id bigint references flight_schedules on delete set null;
create index on flights (garden_id, status) where status in ('requested', 'flying');
