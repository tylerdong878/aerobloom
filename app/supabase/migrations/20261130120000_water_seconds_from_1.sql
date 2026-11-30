-- A bed can water for as little as 1 s, for a pump that moves a lot of water quickly
alter table beds drop constraint beds_water_seconds_check;
alter table beds add constraint beds_water_seconds_check check (water_seconds between 1 and 120);
