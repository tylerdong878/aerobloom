-- AeroBloom's schema: gardens shared by their members, the beds in them, the Caretaker's
-- readings, drone flights with their video and photos, and what SAM 3 found in them.
--
-- Every row that belongs to a garden carries garden_id, so one row-level-security rule
-- (is_garden_member) covers every table. Child rows point at beds and flights with
-- composite keys (bed_id, garden_id), so a row can't reference another garden's bed.
-- Files live in the private "media" storage bucket under <garden_id>/...; the media table
-- holds their paths.

create type garden_role as enum ('owner', 'member');
create type device_kind as enum ('caretaker');
create type command_type as enum ('water');
create type command_status as enum ('pending', 'sent', 'done', 'failed');
create type flight_trigger as enum ('manual', 'schedule', 'threshold');
create type flight_status as enum ('requested', 'flying', 'completed', 'aborted', 'failed');
create type media_kind as enum ('flight_video', 'bed_clip', 'bed_photo', 'upload');
create type watering_trigger as enum ('schedule', 'drone', 'manual', 'sensor');
create type watering_mode as enum ('smart', 'fixed');
create type flight_days as enum ('daily', 'weekdays', 'weekends');
create type flight_scope as enum ('all', 'flagged');
create type event_type as enum ('inspect', 'water', 'alert', 'flight');


-- People and gardens

create table profiles (
    id uuid primary key references auth.users on delete cascade,
    display_name text,
    created_at timestamptz not null default now()
);

create table gardens (
    id bigint generated always as identity primary key,
    name text not null check (char_length(name) between 1 and 60),
    -- Schedules run in this time zone; the backend checks it's a real IANA name.
    timezone text not null default 'America/New_York',
    created_by uuid default auth.uid() references auth.users on delete set null,
    created_at timestamptz not null default now()
);

create table garden_members (
    garden_id bigint not null references gardens on delete cascade,
    user_id uuid not null references auth.users on delete cascade,
    role garden_role not null default 'member',
    joined_at timestamptz not null default now(),
    primary key (garden_id, user_id)
);
create index on garden_members (user_id);


-- Garden layout

create table beds (
    id bigint generated always as identity primary key,
    garden_id bigint not null references gardens on delete cascade,
    crop text not null check (char_length(crop) between 1 and 40),
    planted_on date,
    plant_count integer not null default 1 check (plant_count between 1 and 99),
    threshold_pct integer not null default 30 check (threshold_pct between 5 and 80),
    water_seconds integer not null default 40 check (water_seconds between 5 and 120),
    auto_water boolean not null default false,
    -- The navigator's waypoint next to this bed, e.g. "bed_1"
    waypoint text check (char_length(waypoint) <= 40),
    -- The ArUco marker at the bed, where the drone films
    marker_id integer check (marker_id >= 0),
    -- Position on the dashboard's garden map, and in the drone's map when known
    row integer not null,
    col integer not null,
    x_m real,
    y_m real,
    created_at timestamptz not null default now(),
    unique (id, garden_id),
    unique (garden_id, marker_id)
);
create index on beds (garden_id);


-- Devices and sensors

create table devices (
    id text primary key,  -- the device_id the firmware sends
    garden_id bigint references gardens on delete set null,  -- null until someone pairs it
    name text check (char_length(name) <= 60),
    kind device_kind not null default 'caretaker',
    -- The device sends a token with each request; the backend compares it to this hash.
    token_hash text,
    last_seen_at timestamptz,
    created_at timestamptz not null default now(),
    unique (id, garden_id)  -- for commands, which must be for a device in their garden
);
create index on devices (garden_id);

-- The Caretaker's air and light, every few seconds. Measures the whole garden, not a bed.
create table readings (
    id bigint generated always as identity primary key,
    device_id text not null references devices on delete cascade,
    -- The device's garden when the reading arrived, so history stays put if it's re-paired
    garden_id bigint references gardens on delete cascade,
    ts timestamptz not null default now(),
    uptime_ms bigint,
    -- AS7341 spectral channels, raw counts
    light_415nm integer,
    light_445nm integer,
    light_480nm integer,
    light_515nm integer,
    light_555nm integer,
    light_590nm integer,
    light_630nm integer,
    light_680nm integer,
    light_clear integer,
    light_nir integer,
    -- BME280
    air_temperature_c real,
    air_humidity_percent real,
    air_pressure_hpa real
);
create index on readings (garden_id, ts desc);
create index on readings (device_id, ts desc);

-- One soil probe in one bed. Filled once the probes are wired to the Caretaker.
create table soil_readings (
    id bigint generated always as identity primary key,
    device_id text not null references devices on delete cascade,
    garden_id bigint not null,
    bed_id bigint not null,
    ts timestamptz not null default now(),
    moisture_pct real,
    soil_temp_c real,
    nitrogen real,  -- mg/kg
    phosphorus real,
    potassium real,
    foreign key (bed_id, garden_id) references beds (id, garden_id) on delete cascade
);
create index on soil_readings (bed_id, ts desc);
create index on soil_readings (garden_id, ts desc);

-- Work for a device, which polls for it since it can only make outbound requests.
-- For "water", payload is {"bed_id", "seconds"}.
create table device_commands (
    id bigint generated always as identity primary key,
    device_id text not null,
    garden_id bigint not null references gardens on delete cascade,
    type command_type not null,
    payload jsonb not null default '{}',
    status command_status not null default 'pending',
    requested_by uuid default auth.uid() references auth.users on delete set null,
    created_at timestamptz not null default now(),
    acked_at timestamptz,
    -- Members queue commands themselves, so only for a device paired with their garden
    foreign key (device_id, garden_id) references devices (id, garden_id) on delete cascade
);
create index device_commands_pending on device_commands (device_id, created_at) where status = 'pending';


-- Drone flights and media

-- One flight: origin, to the bed's marker (or over the whole garden), and back
create table flights (
    id bigint generated always as identity primary key,
    garden_id bigint not null references gardens on delete cascade,
    bed_id bigint,  -- the target; null for a pass over the whole garden
    trigger flight_trigger not null,
    requested_by uuid default auth.uid() references auth.users on delete set null,
    status flight_status not null default 'requested',
    requested_at timestamptz not null default now(),
    took_off_at timestamptz,
    reached_target_at timestamptz,
    landed_at timestamptz,
    battery_start_pct integer check (battery_start_pct between 0 and 100),
    battery_end_pct integer check (battery_end_pct between 0 and 100),
    error text,
    unique (id, garden_id),
    foreign key (bed_id, garden_id) references beds (id, garden_id) on delete set null (bed_id)
);
create index on flights (garden_id, requested_at desc);

-- Every file in the media bucket: flight video, clips and photos at a bed, uploads
create table media (
    id bigint generated always as identity primary key,
    garden_id bigint not null references gardens on delete cascade,
    kind media_kind not null,
    flight_id bigint,
    bed_id bigint,
    marker_id integer,  -- the ArUco marker in view, for captures at a bed
    storage_path text not null unique,  -- in the media bucket, starting with <garden_id>/
    thumbnail_path text,  -- a JPEG still for videos, so lists don't load the video
    content_type text not null,
    bytes bigint,
    width integer,  -- pixels; plant outlines from SAM 3 are in this space
    height integer,
    duration_s real,  -- videos only
    pose jsonb,  -- where the drone was: {"x_m", "y_m", "z_m", "yaw_deg"}
    source text,  -- the original file name
    captured_at timestamptz not null default now(),
    -- Null while the file is only on the ground-station laptop, waiting for internet
    uploaded_at timestamptz,
    unique (id, garden_id),
    foreign key (flight_id, garden_id) references flights (id, garden_id) on delete set null (flight_id),
    foreign key (bed_id, garden_id) references beds (id, garden_id) on delete set null (bed_id),
    -- Members can write these rows, and the backend signs and deletes the files with full
    -- access, so a row may only point at its own garden's files
    constraint media_path_in_garden check (
        split_part(storage_path, '/', 1) = garden_id::text
        and (thumbnail_path is null or split_part(thumbnail_path, '/', 1) = garden_id::text)
    )
);
create index on media (garden_id, captured_at desc);
create index on media (flight_id);
create index on media (bed_id, captured_at desc);
create index media_not_uploaded on media (captured_at) where uploaded_at is null;


-- Analysis

-- What a model found in one photo of a bed
create table inspections (
    id bigint generated always as identity primary key,
    garden_id bigint not null,
    bed_id bigint not null,
    flight_id bigint,
    media_id bigint not null,
    ts timestamptz not null default now(),
    model text not null default 'sam3',
    model_version text,
    plant_count integer,
    plants jsonb not null default '[]',  -- each plant's outline (polygons in pixels) and confidence
    health_score real check (health_score between 0 and 1),  -- as in PlantHealth.msg
    findings text[] not null default '{}',
    foreign key (bed_id, garden_id) references beds (id, garden_id) on delete cascade,
    foreign key (flight_id, garden_id) references flights (id, garden_id) on delete set null (flight_id),
    foreign key (media_id, garden_id) references media (id, garden_id) on delete cascade
);
create index on inspections (bed_id, ts desc);
create index on inspections (garden_id, ts desc);


-- Watering and schedules

create table watering_runs (
    id bigint generated always as identity primary key,
    garden_id bigint not null,
    bed_id bigint not null,
    ts timestamptz not null default now(),
    trigger watering_trigger not null,
    requested_by uuid references auth.users on delete set null,
    command_id bigint references device_commands on delete set null,
    seconds integer not null,
    liters real not null,
    moisture_before real,
    moisture_after real,
    foreign key (bed_id, garden_id) references beds (id, garden_id) on delete cascade
);
create index on watering_runs (garden_id, ts desc);
create index on watering_runs (bed_id, ts desc);

-- One row per garden, created with it
create table watering_settings (
    garden_id bigint primary key references gardens on delete cascade,
    mode watering_mode not null default 'smart',
    quiet_start time not null default '22:00',
    quiet_end time not null default '06:00',
    max_runs_per_day integer not null default 3 check (max_runs_per_day between 1 and 10),
    fixed_time time not null default '07:00',
    -- 0 is Sunday, like JavaScript's Date.getDay()
    fixed_days smallint[] not null default '{1,3,5}' check (fixed_days <@ '{0,1,2,3,4,5,6}'),
    updated_by uuid references auth.users on delete set null,
    updated_at timestamptz not null default now()
);

create table flight_schedules (
    id bigint generated always as identity primary key,
    garden_id bigint not null references gardens on delete cascade,
    time time not null,
    days flight_days not null default 'daily',
    scope flight_scope not null default 'all',
    active boolean not null default true,
    created_by uuid default auth.uid() references auth.users on delete set null,
    created_at timestamptz not null default now()
);
create index on flight_schedules (garden_id);


-- History

create table events (
    id bigint generated always as identity primary key,
    garden_id bigint not null references gardens on delete cascade,
    ts timestamptz not null default now(),
    type event_type not null,
    bed_id bigint,  -- no foreign key: the history outlives the bed
    actor uuid default auth.uid() references auth.users on delete set null,
    detail text not null,
    result text not null
);
create index on events (garden_id, id desc);


-- Who can see what

create function is_garden_member(garden bigint) returns boolean
language sql stable security definer set search_path = ''
as $$
    select exists (
        select 1 from public.garden_members
        where garden_id = garden and user_id = (select auth.uid())
    )
$$;

create function is_garden_owner(garden bigint) returns boolean
language sql stable security definer set search_path = ''
as $$
    select exists (
        select 1 from public.garden_members
        where garden_id = garden and user_id = (select auth.uid()) and role = 'owner'
    )
$$;

-- Whether the signed-in user and this one are in a garden together
create function shares_garden(other uuid) returns boolean
language sql stable security definer set search_path = ''
as $$
    select exists (
        select 1 from public.garden_members mine
        join public.garden_members theirs using (garden_id)
        where mine.user_id = (select auth.uid()) and theirs.user_id = other
    )
$$;

-- The garden a storage path belongs to: its first folder, or null if that isn't a number
create function path_garden_id(path text) returns bigint
language sql immutable
as $$
    select case when split_part(path, '/', 1) ~ '^\d+$' then split_part(path, '/', 1)::bigint end
$$;

do $$
declare
    t text;
begin
    for t in select tablename from pg_tables where schemaname = 'public' loop
        execute format('alter table public.%I enable row level security', t);
    end loop;

    -- Members can do anything with these
    foreach t in array array['beds', 'flights', 'media', 'inspections', 'device_commands'] loop
        execute format(
            'create policy "Members manage %1$s" on public.%1$I for all to authenticated
             using (public.is_garden_member(garden_id)) with check (public.is_garden_member(garden_id))',
            t);
    end loop;

    -- Members only read these; the backend writes them with the service role
    foreach t in array array['devices', 'readings', 'soil_readings', 'watering_runs',
                             'events', 'watering_settings', 'flight_schedules'] loop
        execute format(
            'create policy "Members read %1$s" on public.%1$I for select to authenticated
             using (public.is_garden_member(garden_id))',
            t);
    end loop;

    -- Only the owner changes the garden's schedules
    foreach t in array array['watering_settings', 'flight_schedules'] loop
        execute format(
            'create policy "Owners change %1$s" on public.%1$I for all to authenticated
             using (public.is_garden_owner(garden_id)) with check (public.is_garden_owner(garden_id))',
            t);
    end loop;
end $$;

-- So the backend can log an event while acting as the user
create policy "Members add events" on events for insert to authenticated
    with check (is_garden_member(garden_id));

-- Members see the device, not its token
revoke select on devices from anon, authenticated;
grant select (id, garden_id, name, kind, last_seen_at, created_at) on devices to authenticated;

create policy "Members see their gardens" on gardens for select to authenticated
    -- created_by too, so the insert can return the row before the owner membership exists
    using (is_garden_member(id) or created_by = (select auth.uid()));
create policy "Signed-in users create gardens" on gardens for insert to authenticated
    with check (created_by = (select auth.uid()));
create policy "Owners change their gardens" on gardens for update to authenticated
    using (is_garden_owner(id)) with check (is_garden_owner(id));
create policy "Owners delete their gardens" on gardens for delete to authenticated
    using (is_garden_owner(id));

create policy "Members see each other" on garden_members for select to authenticated
    using (is_garden_member(garden_id));
create policy "Owners add members" on garden_members for insert to authenticated
    with check (is_garden_owner(garden_id));
create policy "Owners change roles" on garden_members for update to authenticated
    using (is_garden_owner(garden_id)) with check (is_garden_owner(garden_id));
create policy "Owners remove members, members leave" on garden_members for delete to authenticated
    using (is_garden_owner(garden_id) or user_id = (select auth.uid()));

create policy "Profiles of yourself and your gardeners" on profiles for select to authenticated
    using (id = (select auth.uid()) or shares_garden(id));
create policy "Edit your own profile" on profiles for update to authenticated
    using (id = (select auth.uid())) with check (id = (select auth.uid()));


-- Setup that happens by itself

create function handle_new_user() returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
    insert into public.profiles (id, display_name)
    values (new.id, coalesce(new.raw_user_meta_data ->> 'full_name', split_part(new.email, '@', 1)));
    return new;
end
$$;

create trigger on_auth_user_created
    after insert on auth.users
    for each row execute function handle_new_user();

-- The creator owns the new garden, and it starts with default watering settings
create function handle_new_garden() returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
    if new.created_by is not null then
        insert into public.garden_members (garden_id, user_id, role)
        values (new.id, new.created_by, 'owner');
    end if;
    insert into public.watering_settings (garden_id) values (new.id);
    return new;
end
$$;

create trigger on_garden_created
    after insert on gardens
    for each row execute function handle_new_garden();


-- Storage

insert into storage.buckets (id, name, public) values ('media', 'media', false);

-- Users only read; the backend uploads and deletes with the service role
create policy "Members read their garden's files" on storage.objects for select to authenticated
    using (bucket_id = 'media' and public.is_garden_member(public.path_garden_id(name)));
