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

-- A real photo of tomato plants with the AprilTag in view, so the dashboard has one bed photo
-- to show. The file is seed-media/1/beds/1/tomato-closeup.jpg, which config.toml uploads to
-- the media bucket on a reset; the plants and analyses are what SAM 3 found in it.
with photo as (
    insert into media (garden_id, kind, bed_id, storage_path, content_type, bytes, width, height,
                       source, captured_at, uploaded_at)
    select b.garden_id, 'bed_photo', b.id, format('%s/beds/%s/tomato-closeup.jpg', b.garden_id, b.id),
           'image/jpeg', 188514, 960, 720, 'tomato-closeup.jpg',
           now() - interval '1 day', now() - interval '1 day'
    from beds b where b.waypoint = 'bed_1'
    returning id, garden_id, bed_id, captured_at
)
insert into inspections (garden_id, bed_id, media_id, ts, model, model_version, plant_count, plants,
                         scale_mm_per_px, analyses)
select garden_id, bed_id, id, captured_at + interval '1 second', 'sam3', 'facebook/sam3', 4,
       $json$[{"outline":[[[841,477],[835,480],[841,481]],[[842,463],[840,466],[842,466]],[[718,323],[715,323],[711,328],[696,327],[688,324],[681,325],[681,341],[686,345],[686,353],[701,360],[707,360],[714,353],[722,351],[728,343],[728,339],[723,337]],[[617,258],[622,263],[622,258]],[[624,65],[620,63],[614,66],[622,67]],[[795,55],[798,56],[798,54]],[[832,8],[835,9],[838,6],[833,6]],[[763,4],[761,4],[761,9],[764,6]],[[773,2],[766,4],[770,11],[762,13],[768,43],[760,55],[753,61],[754,65],[758,66],[761,61],[771,60],[774,64],[773,74],[777,77],[779,74],[779,64],[789,50],[792,49],[798,52],[813,45],[810,43],[810,39],[805,38],[802,34],[798,35],[784,31],[787,25],[780,11],[784,11],[785,5]],[[695,7],[692,15],[684,25],[679,26],[667,23],[664,25],[664,31],[656,37],[657,41],[654,42],[651,39],[643,47],[643,52],[641,54],[638,53],[641,59],[641,72],[645,70],[646,74],[643,76],[642,82],[637,78],[633,86],[633,93],[641,101],[639,106],[644,109],[640,110],[636,107],[627,106],[625,110],[620,111],[622,121],[627,126],[630,122],[635,121],[636,116],[641,113],[644,122],[648,123],[650,117],[654,116],[662,123],[664,128],[662,133],[657,136],[656,141],[658,149],[662,148],[662,156],[666,161],[654,173],[645,172],[641,176],[658,191],[663,192],[671,187],[682,188],[696,197],[701,203],[709,204],[713,201],[711,198],[714,181],[712,174],[720,167],[735,165],[740,162],[746,163],[738,171],[739,175],[736,178],[724,178],[722,180],[726,185],[725,188],[735,186],[738,191],[731,194],[731,197],[725,197],[724,203],[730,216],[729,220],[725,221],[721,216],[718,217],[710,213],[715,219],[713,228],[717,234],[717,239],[714,242],[708,243],[701,240],[702,243],[698,245],[691,243],[688,239],[678,241],[667,238],[664,232],[657,232],[655,228],[651,231],[651,224],[643,218],[640,222],[636,223],[635,228],[629,226],[625,228],[629,231],[623,234],[623,243],[629,248],[628,251],[631,254],[628,261],[632,261],[635,257],[640,259],[645,265],[651,264],[655,267],[662,261],[661,255],[665,255],[667,260],[677,263],[677,257],[684,257],[687,252],[690,252],[693,258],[686,270],[691,273],[696,266],[695,263],[703,256],[706,249],[710,248],[728,254],[737,263],[747,261],[754,255],[774,259],[782,264],[790,274],[796,296],[787,319],[796,326],[813,332],[819,337],[838,341],[841,348],[849,352],[853,357],[854,372],[858,376],[868,377],[885,385],[885,391],[881,394],[860,393],[854,394],[847,404],[846,428],[841,444],[841,454],[844,455],[847,443],[854,437],[868,440],[876,450],[875,466],[878,470],[878,478],[882,484],[886,484],[891,479],[896,467],[912,464],[925,447],[926,441],[933,429],[940,397],[936,356],[944,346],[954,341],[956,336],[949,327],[945,316],[949,306],[946,301],[949,295],[946,280],[951,272],[950,268],[954,254],[951,249],[951,236],[957,225],[956,200],[954,196],[956,166],[954,153],[955,85],[952,79],[956,68],[954,63],[956,57],[955,38],[956,30],[959,27],[959,17],[952,5],[947,7],[941,3],[927,0],[918,0],[912,6],[911,16],[914,19],[906,23],[900,22],[896,18],[901,16],[902,6],[893,0],[875,3],[874,10],[871,13],[864,12],[859,3],[851,4],[845,13],[839,15],[843,31],[838,32],[827,42],[820,42],[819,48],[821,53],[818,62],[800,65],[790,77],[771,87],[769,83],[764,86],[736,74],[719,78],[714,77],[713,71],[716,65],[724,62],[732,67],[732,58],[725,52],[706,53],[702,48],[693,46],[694,41],[704,35],[712,16],[711,14],[699,17]]],"confidence":0.507},{"outline":[[[831,704],[831,711],[839,716],[851,718],[878,717],[878,712],[872,703]],[[911,543],[907,539],[908,529],[898,528],[894,529],[890,535],[878,536],[865,545],[910,546]],[[183,499],[188,501],[188,498]],[[712,321],[714,324],[716,323],[715,320]],[[698,287],[696,289],[696,300],[701,301],[702,296],[699,293],[701,290]],[[734,268],[733,276],[736,277]],[[188,265],[187,271],[191,271],[188,269]],[[731,263],[730,265],[732,266]],[[64,247],[61,248],[61,252],[64,250]],[[69,236],[65,243],[68,243]],[[121,243],[126,240],[128,233],[134,241],[138,241],[141,238],[137,236],[134,230],[128,229],[124,233]],[[703,116],[708,117],[708,115]],[[719,115],[726,117],[728,113],[720,113]],[[11,33],[18,37],[18,35]],[[473,18],[470,26],[475,37],[488,39],[493,33],[494,23],[488,20],[484,21],[479,18]],[[312,17],[312,20],[318,19]],[[6,9],[4,20],[8,26],[11,24],[19,26],[17,24],[18,21],[23,25],[28,24],[26,21],[18,18],[10,8]],[[448,0],[441,9],[446,10],[449,8],[450,3]],[[0,33],[0,46],[3,49],[4,56],[7,58],[7,66],[11,68],[7,71],[5,67],[5,71],[0,76],[0,82],[4,90],[4,100],[9,110],[0,123],[0,142],[35,132],[41,135],[22,157],[11,163],[8,171],[0,177],[0,198],[3,201],[0,202],[0,242],[3,243],[5,252],[14,262],[8,269],[5,267],[0,271],[2,273],[0,274],[0,291],[8,291],[13,287],[28,283],[41,276],[55,259],[55,254],[50,259],[41,260],[33,256],[31,248],[35,244],[36,239],[34,236],[36,233],[35,226],[30,222],[24,222],[23,218],[32,216],[38,205],[37,197],[41,187],[58,164],[68,161],[77,152],[88,146],[109,149],[116,154],[118,160],[115,165],[105,165],[97,168],[87,178],[86,187],[78,198],[77,208],[71,219],[71,227],[73,228],[81,225],[97,205],[112,195],[116,184],[126,173],[132,170],[131,167],[138,165],[148,166],[156,174],[163,186],[176,199],[177,205],[182,208],[191,225],[191,229],[185,237],[162,246],[168,248],[165,256],[167,263],[165,270],[171,265],[175,266],[169,258],[174,255],[173,253],[177,249],[182,249],[188,240],[191,243],[195,243],[195,253],[201,254],[205,258],[205,266],[209,269],[207,273],[195,273],[199,274],[205,281],[201,308],[194,315],[196,322],[192,334],[202,341],[198,343],[195,349],[188,352],[183,352],[178,348],[173,358],[176,361],[163,375],[159,383],[162,385],[178,385],[194,381],[198,383],[238,366],[248,368],[248,377],[237,385],[234,390],[236,398],[230,402],[218,404],[216,409],[204,419],[184,459],[183,469],[188,472],[197,472],[213,467],[228,466],[242,461],[254,450],[264,446],[270,448],[276,461],[273,467],[275,491],[270,493],[268,497],[251,493],[246,488],[242,472],[238,468],[234,482],[234,501],[214,526],[174,533],[157,532],[147,527],[136,515],[111,508],[108,505],[108,496],[102,480],[91,471],[76,464],[60,463],[34,474],[28,483],[27,491],[20,504],[23,519],[19,525],[18,534],[7,554],[0,561],[0,618],[9,623],[0,629],[0,658],[5,664],[3,672],[0,673],[0,698],[3,699],[5,711],[11,716],[33,716],[38,712],[47,716],[52,715],[84,667],[88,667],[102,681],[118,685],[150,681],[159,676],[163,677],[161,685],[146,689],[131,700],[127,709],[121,715],[127,717],[138,715],[170,716],[179,711],[178,707],[183,706],[201,707],[202,711],[208,715],[259,716],[268,714],[278,717],[288,716],[291,709],[296,709],[311,717],[329,716],[332,712],[338,716],[348,717],[399,714],[409,716],[475,715],[489,717],[564,716],[570,718],[596,716],[602,711],[608,701],[612,703],[613,713],[618,718],[662,716],[665,714],[711,717],[716,713],[717,707],[722,707],[722,711],[726,715],[737,717],[758,717],[766,715],[770,711],[794,714],[804,713],[813,716],[821,708],[816,703],[794,702],[788,698],[788,673],[786,668],[788,623],[787,596],[785,591],[788,584],[788,552],[798,547],[851,548],[862,545],[861,543],[851,544],[838,541],[833,536],[826,513],[828,510],[840,513],[852,511],[858,505],[858,495],[856,490],[849,485],[835,489],[825,487],[818,494],[813,488],[816,483],[799,463],[798,460],[800,458],[794,458],[790,451],[796,446],[797,439],[801,439],[808,432],[811,424],[814,424],[821,432],[828,436],[835,437],[838,435],[840,428],[836,392],[838,390],[875,389],[876,386],[848,376],[848,357],[834,352],[814,353],[811,350],[810,338],[794,334],[782,325],[770,324],[759,319],[725,295],[716,284],[704,283],[703,285],[704,288],[713,294],[714,298],[711,309],[720,312],[719,308],[722,308],[724,321],[730,329],[729,342],[722,355],[716,359],[716,364],[720,368],[718,371],[714,372],[709,369],[695,370],[681,361],[677,356],[675,348],[667,342],[672,338],[669,332],[672,315],[668,306],[657,300],[655,294],[651,293],[641,280],[641,276],[632,271],[631,266],[638,253],[646,250],[640,247],[641,239],[651,244],[655,242],[657,248],[661,249],[662,253],[681,270],[693,272],[711,244],[715,229],[727,226],[725,224],[727,222],[734,221],[730,220],[723,213],[718,212],[710,204],[698,204],[696,202],[696,199],[701,197],[698,189],[701,188],[695,184],[695,181],[690,182],[693,190],[692,193],[678,186],[684,181],[681,179],[683,168],[686,168],[688,176],[711,172],[717,166],[748,159],[754,153],[759,143],[769,140],[776,134],[790,115],[796,101],[796,95],[798,93],[802,95],[804,90],[802,80],[798,81],[798,87],[789,85],[768,92],[755,81],[741,75],[727,79],[719,78],[712,82],[707,82],[705,78],[700,76],[692,78],[687,86],[694,95],[705,97],[707,102],[723,104],[725,102],[728,103],[734,97],[741,106],[744,103],[748,103],[752,108],[758,109],[758,112],[748,116],[754,118],[759,130],[749,132],[749,130],[756,129],[756,127],[749,126],[742,128],[744,131],[741,133],[738,127],[736,132],[732,132],[722,122],[720,122],[718,127],[715,122],[702,121],[700,115],[698,115],[698,124],[703,131],[691,133],[678,147],[675,142],[676,123],[665,121],[671,113],[673,115],[677,113],[674,108],[669,107],[663,101],[662,96],[651,94],[639,104],[639,109],[635,114],[630,114],[631,108],[626,107],[622,103],[617,103],[610,98],[597,99],[595,101],[574,101],[559,84],[547,79],[534,79],[529,74],[534,64],[549,56],[559,41],[559,27],[552,18],[531,18],[522,21],[516,28],[515,43],[512,46],[504,45],[498,51],[494,51],[484,47],[477,49],[462,48],[452,40],[440,39],[435,35],[435,29],[432,23],[429,22],[426,23],[426,28],[430,40],[427,43],[421,42],[419,40],[419,26],[417,22],[423,16],[422,12],[408,7],[409,11],[401,17],[401,20],[408,26],[410,36],[418,44],[417,56],[420,60],[417,70],[409,74],[398,73],[392,68],[382,67],[371,60],[361,57],[337,67],[332,67],[329,64],[327,55],[323,52],[322,48],[329,42],[340,42],[343,38],[342,33],[346,32],[348,35],[350,29],[355,26],[354,19],[347,10],[348,4],[331,2],[327,5],[327,13],[320,24],[316,42],[312,47],[308,48],[301,47],[295,43],[291,44],[287,40],[289,36],[301,30],[304,22],[300,7],[294,2],[285,4],[272,13],[259,13],[246,9],[239,2],[223,2],[221,0],[216,2],[211,0],[202,1],[196,8],[194,16],[188,15],[184,18],[188,32],[191,34],[197,32],[198,38],[188,47],[180,47],[164,36],[162,23],[150,6],[141,2],[124,3],[120,0],[110,0],[106,6],[98,8],[94,12],[88,23],[77,31],[76,36],[64,48],[58,49],[62,51],[64,56],[44,66],[27,55],[27,50],[37,53],[39,48],[30,38],[32,36],[25,31],[24,27],[21,28],[24,30],[24,39],[18,46],[10,40],[9,35]]],"confidence":0.81},{"outline":[[[728,258],[712,252],[707,253],[703,262],[691,277],[684,275],[675,265],[670,265],[667,268],[667,272],[663,276],[663,289],[678,316],[699,322],[704,322],[710,317],[722,316],[722,308],[716,304],[706,290],[705,283],[708,280],[727,294],[736,295],[739,291],[739,275],[736,266]]],"confidence":0.503},{"outline":[[[752,257],[738,268],[740,274],[740,293],[737,297],[744,304],[756,302],[760,306],[764,306],[772,319],[778,319],[786,313],[789,303],[792,301],[792,283],[789,281],[789,275],[782,265],[775,260],[764,257]]],"confidence":0.518}]$json$,
       1.2605,
       $json${"canopy_area":{"version":1,"metrics":{"canopy_cm2":8207.6},"regions":[],"note":null},"leaf_colour":{"version":1,"metrics":{"green_pct":95.6,"yellow_pct":2.9,"discoloured_pct":1.6},"regions":[],"note":null},"ripeness":{"version":2,"metrics":{"green":4.0,"ripening":0.0,"ripe":9.0},"regions":[{"metric":"green","outline":[[[123,177],[117,188],[117,201],[120,204],[120,212],[123,218],[131,225],[154,239],[175,239],[186,230],[189,222],[172,195],[159,181],[159,178],[148,170],[141,170]]]},{"metric":"green","outline":[[[667,0],[667,9],[674,14],[682,14],[689,6],[689,0]]]},{"metric":"ripe","outline":[[[728,258],[708,252],[700,267],[691,278],[684,275],[675,265],[670,264],[667,267],[667,271],[663,276],[663,290],[667,298],[673,303],[677,316],[704,322],[710,317],[722,314],[722,310],[713,302],[712,295],[703,289],[702,284],[707,279],[711,279],[730,296],[735,296],[739,291],[739,275],[736,271],[736,266]]]},{"metric":"ripe","outline":[[[750,258],[740,266],[739,301],[743,305],[753,302],[761,304],[770,311],[771,319],[778,319],[786,313],[789,303],[792,301],[792,283],[789,281],[789,275],[782,265],[775,260],[764,257]]]},{"metric":"ripe","outline":[[[276,460],[272,455],[272,450],[260,448],[247,459],[247,464],[272,464]],[[248,368],[239,367],[228,370],[217,380],[213,393],[210,396],[210,411],[215,409],[220,402],[232,399],[236,385],[249,371]]]},{"metric":"ripe","outline":[[[722,178],[717,185],[723,193],[723,201],[727,206],[727,212],[733,217],[744,217],[748,214],[749,201],[752,199],[752,183],[735,176]]]},{"metric":"green","outline":[[[230,249],[230,257],[237,271],[248,277],[264,281],[282,279],[292,268],[292,264],[296,260],[296,249],[294,247],[264,250],[258,247],[234,243]]]},{"metric":"ripe","outline":[[[300,233],[300,241],[313,251],[328,259],[335,256],[335,251],[322,238],[308,230]],[[237,143],[233,151],[233,158],[236,162],[237,176],[240,178],[240,181],[260,182],[269,190],[271,198],[276,201],[286,186],[291,166],[293,168],[293,213],[332,234],[345,245],[352,241],[356,234],[349,228],[349,224],[346,221],[332,220],[317,215],[314,212],[303,210],[296,203],[300,193],[307,184],[324,172],[342,166],[339,156],[332,150],[321,150],[315,155],[296,150],[289,150],[264,138],[241,140]]]},{"metric":"ripe","outline":[[[741,163],[717,170],[717,174],[735,171]],[[694,118],[689,118],[680,126],[677,139],[682,139],[696,123]]]},{"metric":"ripe","outline":[[[637,273],[644,279],[648,287],[651,289],[656,288],[656,285],[659,283],[658,275],[648,270],[641,270]]]},{"metric":"green","outline":[[[754,193],[753,208],[757,214],[763,216],[772,216],[774,214],[786,215],[786,196],[782,190],[768,185],[759,188]]]},{"metric":"ripe","outline":[[[422,32],[420,34],[420,41],[424,49],[426,49],[429,36]],[[454,3],[450,6],[450,11],[445,19],[446,33],[444,36],[458,40],[462,37],[464,22],[462,8]],[[427,0],[428,6],[442,3],[442,0]],[[406,3],[410,9],[421,6],[419,0],[407,0]],[[367,0],[367,9],[363,13],[363,35],[367,40],[367,46],[370,48],[370,51],[384,64],[401,69],[411,69],[416,64],[416,48],[412,38],[409,36],[409,31],[401,25],[386,25],[375,18],[376,15],[392,18],[398,17],[401,14],[399,6],[395,0]]]},{"metric":"ripe","outline":[[[695,120],[690,118],[680,126],[680,131],[677,133],[678,139],[682,139],[689,128],[696,123]]]}],"note":null}}$json$
from photo;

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
