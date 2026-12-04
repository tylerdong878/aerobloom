-- Sample data for the local stack. `supabase db reset` loads it after the migrations;
-- `supabase db push` never sends it to the hosted project.
--
-- Sign in as owner@aerobloom.local or member@aerobloom.local, password "password123".
-- The owner's "Demo garden" holds a week of history, timed relative to now so it always
-- looks current. The member belongs to it and also owns a "Balcony" the owner can't see.
--
-- The media rows have no files behind them (uploaded_at is null), so their images 404.

-- Users. auth.identities is what lets them sign in with a password.
insert into auth.users (
    instance_id, id, aud, role, email, encrypted_password, email_confirmed_at,
    raw_app_meta_data, raw_user_meta_data, created_at, updated_at,
    confirmation_token, recovery_token, email_change, email_change_token_new
)
select '00000000-0000-0000-0000-000000000000', id, 'authenticated', 'authenticated', email,
       extensions.crypt('password123', extensions.gen_salt('bf')), now(),
       '{"provider": "email", "providers": ["email"]}', json_build_object('full_name', name),
       now(), now(), '', '', '', ''
from (values
    ('00000000-0000-4000-a000-000000000001'::uuid, 'owner@aerobloom.local', 'Garden Owner'),
    ('00000000-0000-4000-a000-000000000002'::uuid, 'member@aerobloom.local', 'Garden Member')
) as u (id, email, name);

insert into auth.identities (id, user_id, provider_id, identity_data, provider, last_sign_in_at, created_at, updated_at)
select gen_random_uuid(), id, id::text,
       json_build_object('sub', id::text, 'email', email, 'email_verified', true),
       'email', now(), now(), now()
from auth.users;

-- Gardens. The trigger adds each creator as owner and creates its watering settings.
insert into gardens (name, created_by) values
    ('Demo garden', '00000000-0000-4000-a000-000000000001'),
    ('Balcony', '00000000-0000-4000-a000-000000000002');

insert into garden_members (garden_id, user_id, role)
select id, '00000000-0000-4000-a000-000000000002', 'member' from gardens where name = 'Demo garden';

insert into beds (garden_id, plant, planted_on, plant_count, threshold_pct, water_seconds, auto_water, waypoint, marker_id, row, col, x_m, y_m)
select g.id, b.plant, current_date - b.age_days, b.plant_count, 30, b.water_seconds, b.auto_water,
       'bed_' || b.n, b.n, (b.n - 1) / 3, (b.n - 1) % 3, b.x_m, b.y_m
from gardens g, (values
    (1, 'tomato', 122, 4, 45, true, 1.0, 1.5),
    (2, 'basil', 30, 6, 25, true, 2.5, 1.5),
    (3, 'lettuce', 21, 8, 30, false, 4.0, 1.5),
    (4, 'pepper', 40, 3, 40, false, 1.0, 3.0)
) as b (n, plant, age_days, plant_count, water_seconds, auto_water, x_m, y_m)
where g.name = 'Demo garden';

insert into beds (garden_id, plant, plant_count, threshold_pct, water_seconds, row, col)
select id, 'mint', 2, 35, 20, 0, 0 from gardens where name = 'Balcony';

update watering_settings set mode = 'smart', max_runs_per_day = 2
where garden_id = (select id from gardens where name = 'Demo garden');

insert into flight_schedules (garden_id, time, days, scope, active, created_by)
select g.id, s.time, s.days::flight_days, s.scope::flight_scope, s.active, '00000000-0000-4000-a000-000000000001'
from gardens g, (values
    ('07:30'::time, 'daily', 'all', true),
    ('18:00'::time, 'weekends', 'flagged', false)
) as s (time, days, scope, active)
where g.name = 'Demo garden';


-- The Caretaker and the drone's ground station, with fixed tokens for local runs only
-- (app/backend/devices.py). Real devices get theirs from issue_device_token.py.
insert into devices (id, garden_id, name, kind, token_hash, last_seen_at)
select d.id, g.id, d.name, d.kind::device_kind, encode(sha256(d.token::bytea), 'hex'), now()
from gardens g, (values
    ('esp32-demo', 'Caretaker', 'caretaker', 'abd_local_caretaker'),
    ('drone-demo', 'Ground station', 'drone', 'abd_local_drone')
) as d (id, name, kind, token)
where g.name = 'Demo garden';

-- The Caretaker measures (and, once it reports a pump, waters) every bed in the demo garden
update beds b set device_id = 'esp32-demo'
from gardens g where g.id = b.garden_id and g.name = 'Demo garden';

-- A week of the Caretaker's readings every 5 minutes, simulated step by step so they agree
-- with each other: the sun follows Boston's day length for the date, clouds come in as the
-- pressure falls, the air warms with the light and lags it, the humidity comes from the
-- temperature and a slowly drifting dew point, and the soil lags the air. Each bed dries
-- faster in sun and warmth, and is watered the way watering.py would: the auto-water beds by
-- the smart schedule (below the threshold, outside quiet hours, at most max runs a day), the
-- others by hand from the dashboard, until someone stops watering the pepper and it goes dry.
-- Every sensor adds its own noise. setseed draws the same week on every reset.
select setseed(0.4792);

-- A normally distributed random number (mean 0, standard deviation 1)
create function pg_temp.gauss() returns float8 language sql volatile as
$$ select sqrt(-2 * ln(1 - random())) * cos(2 * pi() * random()) $$;

do $$
declare
    owner constant uuid := '00000000-0000-4000-a000-000000000001';
    member constant uuid := '00000000-0000-4000-a000-000000000002';
    latitude constant float8 := radians(42.36);
    longitude constant float8 := -71.06;
    -- The AS7341's channels, 415 to 680 nm, in full sun
    spectrum constant float8[] := '{900, 1400, 1900, 2300, 2600, 2800, 3100, 2500}';
    garden gardens;
    rules watering_settings;
    t timestamptz := date_bin('5 minutes', now() - interval '7 days', 'epoch');
    booted constant timestamptz := now() - interval '9 days 7 hours 12 minutes';
    clock timestamp;
    -- The weather, carried from one step to the next
    pressure float8 := 1017;
    pressure_trend float8 := -0.01;
    cloud float8 := 0.25;
    warmth float8 := 0;  -- warmer or cooler spells
    air_c float8 := 13;
    dew_c float8 := 8;
    ground_c float8 := 14;
    -- This step's light
    declination float8;
    solar_hour float8;
    sun float8;  -- 0 below the horizon, 1 overhead
    cover float8;
    light float8;  -- what reaches the sensor, on the same scale as sun
    channel float8;
    channels int[];
    -- The beds, by marker_id, and what each one is doing
    bed beds;
    bed_rows beds[];
    dries_per_hour constant float8[] := '{2.0, 1.6, 1.3, 1.6}';  -- tomato, basil, lettuce, pepper
    probe_offset constant float8[] := '{0.8, -1.1, 0.3, -0.4}';
    soil_offset constant float8[] := '{0.3, -0.2, 0.1, -0.4}';
    moisture float8[] := '{55, 41, 48, 57}';
    soaking float8[] := '{0, 0, 0, 0}';
    chill float8[] := '{0, 0, 0, 0}';
    dry_from timestamptz[] := '{null, null, null, null}';
    waiting_run bigint[] := '{null, null, null, null}';  -- runs whose moisture_after is next
    sensed float8;
    soil_c float8;
    i int;
    queued boolean;
    why watering_trigger;
    who uuid;
    runs_today int;
    command_id bigint;
    run_id bigint;
begin
    select * into garden from gardens where name = 'Demo garden';
    select * into rules from watering_settings where garden_id = garden.id;
    select array_agg(b order by b.marker_id) into bed_rows from beds b where b.garden_id = garden.id;

    while t <= now() loop
        clock := t at time zone garden.timezone;

        -- Pressure wanders over a few days; clouds gather as it falls and clear as it rises
        pressure_trend := 0.995 * pressure_trend + 0.0025 * pg_temp.gauss() + 0.00005 * (1013 - pressure);
        pressure := pressure + pressure_trend;
        cloud := least(1, greatest(0, cloud + 0.015 * (least(0.95, greatest(0.02, 0.3 + 0.07 * (1013 - pressure))) - cloud)
                                         + 0.025 * pg_temp.gauss()));
        warmth := 0.995 * warmth + 0.1 * pg_temp.gauss();

        -- The sun's height, from the date and the time of day
        declination := radians(23.44) * sin(2 * pi() * (extract(doy from t) - 81) / 365);
        solar_hour := extract(epoch from t - date_trunc('day', t)) / 3600 + longitude / 15;
        sun := greatest(0, sin(latitude) * sin(declination)
                           + cos(latitude) * cos(declination) * cos(radians(15 * (solar_hour - 12))));
        -- Broken cloud flickers the most
        cover := least(1, greatest(0, cloud + 0.5 * cloud * (1 - cloud) * pg_temp.gauss()));
        light := sun * (1 - 0.75 * cover);

        -- The air takes about 40 minutes to catch up with the light; the dew point rises a
        -- little in the day as the plants breathe out
        air_c := air_c + 0.12 * (12.5 + 22 * light + warmth - air_c);
        dew_c := least(air_c - 0.5, dew_c + 0.03 * (7 + 4 * light + 0.5 * warmth - dew_c) + 0.05 * pg_temp.gauss());
        ground_c := ground_c + 0.012 * (air_c - ground_c);

        -- Cloud makes the light bluer, a low sun redder
        channels := '{}';
        for i in 1..8 loop
            channel := spectrum[i] * light
                       * (1 + 0.25 * cover * (0.5 - (i - 1) / 7.0))
                       * (1 + 0.3 * (1 - least(1, sun / 0.3)) * ((i - 1) / 7.0 - 0.5))
                       * (1 + 0.012 * pg_temp.gauss());
            channels := channels || greatest(0, round(channel + 4 + 3 * random()))::int;
        end loop;

        insert into readings (
            device_id, garden_id, ts, measured_at, uptime_ms,
            light_415nm, light_445nm, light_480nm, light_515nm, light_555nm,
            light_590nm, light_630nm, light_680nm, light_clear, light_nir, light_lux,
            air_temperature_c, air_humidity_percent, air_pressure_hpa
        ) values (
            'esp32-demo', garden.id, t, t, (extract(epoch from t - booted) * 1000)::bigint,
            channels[1], channels[2], channels[3], channels[4], channels[5],
            channels[6], channels[7], channels[8],
            greatest(0, round(30000 * light * (1 + 0.01 * pg_temp.gauss()) + 40 + 20 * random())),
            greatest(0, round(6000 * light * (1 + 0.15 * (1 - least(1, sun / 0.3))) * (1 + 0.015 * pg_temp.gauss()) + 10 * random())),
            greatest(0, round((100000 * light * (1 + 0.02 * pg_temp.gauss()))::numeric, 1)),
            round((air_c + 0.08 * pg_temp.gauss())::numeric, 2),
            round(least(99, 100 * exp(17.62 * dew_c / (243.12 + dew_c) - 17.62 * air_c / (243.12 + air_c))
                            + 0.6 * pg_temp.gauss())::numeric, 2),
            round((pressure + 0.5 * cos(2 * pi() * (solar_hour - 10) / 12) + 0.03 * pg_temp.gauss())::numeric, 2)
        );

        queued := false;
        foreach bed in array bed_rows loop
            i := bed.marker_id;
            -- Drying: faster in sun and warmth, slower as the soil runs out of water. Water
            -- from a run soaks in over a few readings, and any above 60% drains away.
            moisture[i] := moisture[i] - dries_per_hour[i] / 12
                           * (0.3 + 2 * light + 0.03 * greatest(0, air_c - 12))
                           * least(1, (moisture[i] - 8) / 35);
            moisture[i] := moisture[i] + 0.6 * soaking[i];
            soaking[i] := case when soaking[i] > 0.01 then 0.4 * soaking[i] else 0 end;  -- 0.4^n underflows
            moisture[i] := moisture[i] - 0.04 * greatest(0, moisture[i] - 60);
            chill[i] := case when chill[i] > 0.01 then 0.97 * chill[i] else 0 end;

            soil_c := ground_c + soil_offset[i] - chill[i] + 0.05 * pg_temp.gauss();
            -- The capacitive probe reads a little higher in warmer soil
            sensed := round((moisture[i] + probe_offset[i] + 0.12 * (soil_c - 15) + 0.35 * pg_temp.gauss())::numeric, 1);

            insert into soil_readings (device_id, garden_id, bed_id, ts, moisture_pct, soil_temp_c)
            values ('esp32-demo', garden.id, bed.id, t, sensed, round(soil_c::numeric, 1));

            if waiting_run[i] is not null then
                update watering_runs set moisture_after = sensed where id = waiting_run[i];
                waiting_run[i] := null;
            end if;

            -- watering.py's _check_dry
            if sensed < bed.threshold_pct and dry_from[i] is null then
                dry_from[i] := t;
                insert into events (garden_id, ts, type, bed_id, actor, detail, result)
                values (garden.id, t, 'alert', bed.id, null,
                        format('Soil dry: %s%%', round(sensed)), format('Below %s%%', bed.threshold_pct));
            elsif sensed >= bed.threshold_pct + 5 then
                dry_from[i] := null;
            end if;

            why := null;
            if bed.auto_water then
                -- watering.py's _due, in smart mode, one run per reading
                select count(*) into runs_today from watering_runs
                where bed_id = bed.id and local_day = clock::date and watering_runs.trigger <> 'manual';
                if not queued and sensed < bed.threshold_pct
                   and not (rules.quiet_hours_on and (clock::time >= rules.quiet_start or clock::time < rules.quiet_end))
                   and not (rules.max_runs_on and runs_today >= rules.max_runs_per_day) then
                    why := 'sensor';
                    who := null;
                end if;
            -- By hand: whoever checks the garden at 8:00 or 17:30 waters a bed that looks
            -- dry, except that the pepper's been forgotten for the last few days
            elsif clock::time in ('08:00', '17:30') and sensed < 40
                  and (bed.plant <> 'pepper' or t < now() - interval '3 days') then
                why := 'manual';
                who := case when bed.plant = 'lettuce' then member else owner end;
            end if;

            if why is not null then
                insert into device_commands (device_id, garden_id, type, payload, status, requested_by,
                                             created_at, sent_at, acked_at)
                values ('esp32-demo', garden.id, 'water', jsonb_build_object('bed_id', bed.id, 'seconds', bed.water_seconds),
                        'done', who, t, t + interval '3 seconds', t + make_interval(secs => bed.water_seconds + 5))
                returning id into command_id;
                insert into watering_runs (garden_id, bed_id, ts, trigger, requested_by, command_id,
                                           seconds, liters, moisture_before, local_day)
                values (garden.id, bed.id, t, why, who, command_id,
                        bed.water_seconds, round(bed.water_seconds * 0.03, 2), sensed, clock::date)
                returning id into run_id;
                insert into events (garden_id, ts, type, bed_id, actor, detail, result)
                values (garden.id, t, 'water', bed.id, who,
                        format('Watered %s s (%s)', bed.water_seconds, case why when 'manual' then 'by hand' else 'soil dry' end),
                        format('Soil %s%%', round(sensed)));
                waiting_run[i] := run_id;
                soaking[i] := soaking[i] + 28 + 3 * pg_temp.gauss();
                chill[i] := 1;  -- the water's colder than the soil
                queued := true;
            end if;
        end loop;

        t := t + interval '5 minutes';
    end loop;

    foreach bed in array bed_rows loop
        update beds set dry_since = dry_from[bed.marker_id] where id = bed.id;
    end loop;
end
$$;


-- Drone flights: three inspections that went fine and one cut short by the battery
insert into flights (garden_id, bed_id, trigger, requested_by, status, requested_at,
                     took_off_at, reached_target_at, landed_at, battery_start_pct, battery_end_pct, error)
select b.garden_id, b.id, f.trigger::flight_trigger,
       case when f.trigger = 'manual' then '00000000-0000-4000-a000-000000000001'::uuid end,
       f.status::flight_status, a.at, a.at + interval '20 seconds',
       case when f.status = 'completed' then a.at + interval '70 seconds' end,
       a.at + interval '20 seconds' + make_interval(secs => f.seconds),
       f.battery_start, f.battery_end, f.error
from (values
    ('bed_1', 6, 'schedule', 'completed', 150, 94, 79, null),
    ('bed_2', 4, 'manual', 'completed', 160, 90, 74, null),
    ('bed_3', 2, 'schedule', 'completed', 145, 88, 73, null),
    ('bed_4', 1, 'schedule', 'aborted', 40, 21, 15, 'Battery fell under 20% on the way out; returned home')
) as f (waypoint, days_ago, trigger, status, seconds, battery_start, battery_end, error)
join beds b on b.waypoint = f.waypoint
join gardens g on g.id = b.garden_id,
     -- 7:30 in the morning, garden time
     lateral (select (current_date - f.days_ago + time '07:30') at time zone g.timezone as at) as a;

-- Each finished flight leaves its video. The beds' photos, and what SAM 3 found in them, are
-- in seed-tomato-series.sql (the tomato's season) and seed-bed-photos.sql (one of each other bed)
insert into media (garden_id, kind, flight_id, bed_id, marker_id, storage_path, thumbnail_path,
                   content_type, bytes, width, height, duration_s, pose, source, captured_at)
select f.garden_id, 'flight_video'::media_kind, f.id, f.bed_id, null,
       format('%s/flights/%s/flight.mp4', f.garden_id, f.id),
       format('%s/flights/%s/flight.thumb.jpg', f.garden_id, f.id),
       'video/mp4', (extract(epoch from f.landed_at - f.took_off_at) * 190000)::bigint, 960, 720,
       extract(epoch from f.landed_at - f.took_off_at), null, 'flight.mp4', f.took_off_at
from flights f where f.status = 'completed';

insert into events (garden_id, ts, type, bed_id, actor, detail, result)
select garden_id, coalesce(landed_at, requested_at),
       case when status = 'completed' then 'flight' else 'alert' end::event_type,
       bed_id, requested_by,
       coalesce(error, format('Flight to bed_%s and back', (select marker_id from beds where id = bed_id))),
       case when status = 'completed' then 'Completed' else 'Aborted' end
from flights;

-- The history lists events by id, so number them in time order
create temp table sorted_events as select * from events order by ts;
delete from events;
insert into events (garden_id, ts, type, bed_id, actor, detail, result)
select garden_id, ts, type, bed_id, actor, detail, result from sorted_events order by ts;
