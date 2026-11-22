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
    (1, 'tomato', 48, 4, 45, true, 1.0, 1.5),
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

-- A week of the Caretaker's air and light every 5 minutes, following the sun

insert into readings (
    device_id, garden_id, ts, uptime_ms,
    light_415nm, light_445nm, light_480nm, light_515nm, light_555nm,
    light_590nm, light_630nm, light_680nm, light_clear, light_nir,
    air_temperature_c, air_humidity_percent, air_pressure_hpa
)
select 'esp32-demo', g.id, t, (extract(epoch from t - (now() - interval '7 days')) * 1000)::bigint,
       round(sun * 900 + random() * 20), round(sun * 1400 + random() * 20),
       round(sun * 1900 + random() * 30), round(sun * 2300 + random() * 30),
       round(sun * 2600 + random() * 30), round(sun * 2800 + random() * 30),
       round(sun * 3100 + random() * 40), round(sun * 2500 + random() * 40),
       round(sun * 30000 + 50 + random() * 200), round(sun * 6000 + random() * 50),
       round((14 + 9 * sun + random() * 0.6)::numeric, 2),
       round((80 - 30 * sun + random() * 3)::numeric, 2),
       round((1013 + 4 * sin(extract(epoch from t) / 86400 / 3 * 2 * pi()))::numeric, 2)
from gardens g,
     generate_series(now() - interval '7 days', now(), interval '5 minutes') as t,
     -- 0 at night, peaking at 1 around 1 pm local time
     lateral (select greatest(0, sin(pi() * (extract(epoch from (t at time zone g.timezone)::time) / 3600 - 6) / 14)) as sun) as s
where g.name = 'Demo garden';

-- Soil moisture every hour: each bed dries out over 36 hours, then gets watered back up.
-- The phase staggers the beds so they aren't all watered at once.
insert into soil_readings (device_id, garden_id, bed_id, ts, moisture_pct, soil_temp_c)
select 'esp32-demo', b.garden_id, b.id, t,
       round((62 - mod(extract(epoch from t - (now() - interval '7 days')) / 3600 + b.marker_id * 7, 36) * 0.95 + random() * 2)::numeric, 1),
       round((13 + 4 * random())::numeric, 1)
from beds b
join gardens g on g.id = b.garden_id and g.name = 'Demo garden',
     generate_series(now() - interval '7 days', now(), interval '1 hour') as t;

-- The waterings at each refill in the cycle above. Auto-water beds are watered on the
-- moisture threshold, the others on schedule; the pump moves about 1.2 L a minute.
insert into watering_runs (garden_id, bed_id, ts, trigger, seconds, liters, moisture_before, moisture_after)
select b.garden_id, b.id, w.ts, case when b.auto_water then 'sensor' else 'schedule' end::watering_trigger,
       b.water_seconds, round(b.water_seconds * 0.02, 2), 27.8, 62
from beds b
join gardens g on g.id = b.garden_id and g.name = 'Demo garden',
     generate_series(1, 6) as k,
     lateral (select now() - interval '7 days' + make_interval(hours => 36 * k - b.marker_id * 7) as ts) as w
where w.ts between now() - interval '7 days' and now();

-- One manual watering from the dashboard yesterday, through the device's command queue
with command as (
    insert into device_commands (device_id, garden_id, type, payload, status, requested_by, created_at, acked_at)
    select 'esp32-demo', b.garden_id, 'water', json_build_object('bed_id', b.id, 'seconds', 30), 'done',
           '00000000-0000-4000-a000-000000000002', now() - interval '1 day', now() - interval '1 day' + interval '40 seconds'
    from beds b where b.waypoint = 'bed_3'
    returning id, garden_id, requested_by, created_at, (payload ->> 'bed_id')::bigint as bed_id
)
insert into watering_runs (garden_id, bed_id, ts, trigger, requested_by, command_id, seconds, liters, moisture_before, moisture_after)
select garden_id, bed_id, created_at + interval '5 seconds', 'manual', requested_by, id, 30, 0.6, 41.5, 55
from command;

insert into events (garden_id, ts, type, bed_id, actor, detail, result)
select w.garden_id, w.ts, 'water', w.bed_id, w.requested_by,
       format('%s for %s s (%s L), %s', initcap(b.plant), w.seconds, w.liters, w.trigger), 'Watered'
from watering_runs w join beds b on b.id = w.bed_id;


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

-- Each finished flight leaves its video and a photo at the bed's marker
insert into media (garden_id, kind, flight_id, bed_id, marker_id, storage_path, thumbnail_path,
                   content_type, bytes, width, height, duration_s, pose, source, captured_at)
select f.garden_id, 'flight_video'::media_kind, f.id, f.bed_id, null,
       format('%s/flights/%s/flight.mp4', f.garden_id, f.id),
       format('%s/flights/%s/flight.thumb.jpg', f.garden_id, f.id),
       'video/mp4', (extract(epoch from f.landed_at - f.took_off_at) * 190000)::bigint, 960, 720,
       extract(epoch from f.landed_at - f.took_off_at), null, 'flight.mp4', f.took_off_at
from flights f where f.status = 'completed'
union all
select f.garden_id, 'bed_photo'::media_kind, f.id, f.bed_id, b.marker_id,
       format('%s/flights/%s/bed-%s/%s.jpg', f.garden_id, f.id, f.bed_id, gen_random_uuid()), null,
       'image/jpeg', 240000, 960, 720, null,
       json_build_object('x_m', b.x_m, 'y_m', b.y_m, 'z_m', 1.2, 'yaw_deg', 0), 'marker.jpg', f.reached_target_at + interval '3 seconds'
from flights f join beds b on b.id = f.bed_id where f.status = 'completed';

-- A photo of the pepper bed sent from a phone on the dashboard
insert into media (garden_id, kind, bed_id, storage_path, content_type, bytes, width, height, source, captured_at)
select garden_id, 'upload', id, format('%s/uploads/%s.jpg', garden_id, gen_random_uuid()),
       'image/jpeg', 410000, 1600, 1200, 'IMG_2041.jpg', now() - interval '3 hours'
from beds where waypoint = 'bed_4';

-- What SAM 3 found in each photo: one box-shaped outline per plant, spread across the frame
insert into inspections (garden_id, bed_id, flight_id, media_id, ts, model, model_version, plant_count, plants)
select m.garden_id, m.bed_id, m.flight_id, m.id, m.captured_at + interval '1 second', 'sam3', 'facebook/sam3',
       b.plant_count, plants.list
from media m
join beds b on b.id = m.bed_id,
     lateral (
         select jsonb_agg(jsonb_build_object(
                    'outline', jsonb_build_array(jsonb_build_array(
                        jsonb_build_array(x, y), jsonb_build_array(x + w, y),
                        jsonb_build_array(x + w, y + w), jsonb_build_array(x, y + w))),
                    'confidence', round((0.75 + random() * 0.2)::numeric, 3))) as list
         from generate_series(0, b.plant_count - 1) as i,
              lateral (select m.width / (b.plant_count + 1) as w) as size,
              lateral (select (i * m.width / b.plant_count + size.w / 4)::int as x, (m.height / 3)::int as y) as pos
     ) as plants
where m.kind in ('bed_photo', 'upload');

-- A month of weekly photos of the tomato bed, with what its plant type's analyses measured:
-- the canopy filling out, a little yellowing creeping in, and the fruit ripening. (The
-- photo from its flight above has no analyses, like one taken before they existed.)
with week (weeks_ago, canopy_cm2, green_pct, yellow_pct, discoloured_pct, green, ripening, ripe) as (values
    (5,  820, 95.1, 3.2, 1.7, 2, 0, 0),
    (4, 1240, 96.0, 2.6, 1.4, 6, 0, 0),
    (3, 1710, 94.8, 3.9, 1.3, 8, 2, 0),
    (2, 2050, 92.5, 5.6, 1.9, 7, 3, 1),
    (1, 2380, 90.3, 7.4, 2.3, 4, 2, 5)
), photo as (
    insert into media (garden_id, kind, bed_id, storage_path, content_type, bytes, width, height, source, captured_at)
    select b.garden_id, 'bed_photo', b.id, format('%s/beds/%s/%s.jpg', b.garden_id, b.id, gen_random_uuid()),
           'image/jpeg', 240000, 960, 720, format('week-%s.jpg', 6 - w.weeks_ago),
           now() - make_interval(days => 7 * w.weeks_ago)
    from beds b, week w where b.waypoint = 'bed_1'
    returning id, garden_id, bed_id, source, captured_at
)
insert into inspections (garden_id, bed_id, media_id, ts, model, model_version, plant_count, plants,
                         scale_mm_per_px, analyses)
select p.garden_id, p.bed_id, p.id, p.captured_at + interval '1 second', 'sam3', 'facebook/sam3', 1,
       '[{"outline": [[[180, 90], [780, 90], [780, 680], [180, 680]]], "confidence": 0.93}]',
       1.05,
       jsonb_build_object(
           'canopy_area', jsonb_build_object('version', 1, 'regions', '[]'::jsonb, 'note', null,
               'metrics', jsonb_build_object('canopy_cm2', w.canopy_cm2)),
           'leaf_colour', jsonb_build_object('version', 1, 'regions', '[]'::jsonb, 'note', null,
               'metrics', jsonb_build_object('green_pct', w.green_pct, 'yellow_pct', w.yellow_pct,
                                             'discoloured_pct', w.discoloured_pct)),
           'ripeness', jsonb_build_object('version', 1, 'regions', '[]'::jsonb, 'note', null,
               'metrics', jsonb_build_object('green', w.green, 'ripening', w.ripening, 'ripe', w.ripe)))
from photo p
join week w on p.source = format('week-%s.jpg', 6 - w.weeks_ago);

insert into events (garden_id, ts, type, bed_id, actor, detail, result)
select i.garden_id, i.ts, 'inspect', i.bed_id, null,
       format('Photo %s, %s plants', m.source, i.plant_count), 'Inspected'
from inspections i join media m on m.id = i.media_id;

insert into events (garden_id, ts, type, bed_id, actor, detail, result)
select garden_id, coalesce(landed_at, requested_at),
       case when status = 'completed' then 'flight' else 'alert' end::event_type,
       bed_id, requested_by,
       coalesce(error, format('Flight to bed_%s and back', (select marker_id from beds where id = bed_id))),
       case when status = 'completed' then 'Completed' else 'Aborted' end
from flights;
