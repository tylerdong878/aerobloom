-- Each watering rule can be turned off, and keeps its values for when it's turned back on
alter table watering_settings
    add column quiet_hours_on boolean not null default true,
    add column max_runs_on boolean not null default true;
