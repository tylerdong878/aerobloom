-- Devices sign in with a token of their own (app/backend/devices.py): the Caretaker ESP32,
-- and now the drone's ground station, which streams the camera and uploads inspection photos.
alter type device_kind add value 'drone';

-- The backend finds the calling device by its token's hash, so each hash belongs to one device.
create unique index devices_token_hash on devices (token_hash);
