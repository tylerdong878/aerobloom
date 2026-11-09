Goal: add a "plant inspection" behavior to the drone stack. When the drone reaches the
target plant's AprilTag, it confirms the tag ID, records video while flying a small square
in front of the plant, returns to the dock, and delivers the video to the app.

Current state (verify against the code, don't assume):
- The iPhone RTAB-Map map is loaded, the Tello localizes in it, and RViz shows both.
- Navigation works by clicking Publish Point. Straight-line legs work well and the drone
  keeps clear of obstacles.
- Tags: AprilTag 36h11, 0.15 m. IDs: dock/home = 0, checkpoints 1-10, plants 20-29
  (tag_roles.yaml maps 20 -> plant_1 ... 29 -> plant_10).
- App side: FastAPI and/or MQTT. Find out what exists.

PHASE 1: AUDIT AND PLAN. Do NOT write code yet. Report:
1. How navigation works today: which node consumes /clicked_point, how it commands the
   Tello (go / rc / cmd_vel), how it decides a goal is reached, and whether that
   "goal reached" signal is exposed to other nodes.
2. Which node owns the Tello connection, and every place that sends it commands
   (navigation, keepalive/watchdog, FastAPI/djitellopy). There must be exactly one owner.
3. Where tag detections are published (topic, msg type, ID, pose, timestamp) and how
   tag frames hang under map.
4. Video: image topic name, resolution, actual fps received, encoding.
5. The app: FastAPI endpoints, MQTT topics, where media is stored, what the frontend
   shows per plant.
Then adapt the design below to what exists (node names, files, interfaces, params),
list open questions, and wait for my approval.

PHASE 2: DESIGN (adjust to the codebase)

A. Mission interface
- A ROS 2 action, e.g. InspectPlant {goal: plant_id; feedback: state, progress;
  result: success, video_path, error}, callable from the CLI and from the app bridge.
- Map plant_id -> tag ID using tag_roles.yaml. The plant goal is a standoff point in
  front of the plant tag, facing it. Reuse any existing tag -> goal logic.

B. State machine (one node, explicit states, a timeout on every state)
  IDLE -> NAVIGATE (existing navigation) -> VERIFY_TAG -> ALIGN -> RECORD_START ->
  PATTERN -> RECORD_STOP -> RETURN_TO_DOCK -> LAND -> DELIVER
- VERIFY_TAG: require N consecutive fresh detections (< 0.5 s old) of the TARGET tag
  ID. Seeing a different plant's tag must never start recording. If the target isn't
  seen before the timeout: slow yaw search of +/-30 deg, then abort and return to dock.
- ALIGN: servo until the tag is centered, at standoff distance, with yaw facing it
  (tolerances as params).
- PATTERN: a square in the vertical plane facing the plant, with yaw held constant so
  the camera stays on the plant. Configurable in YAML:
    side_cm: 40, speed_cm_s: 15, dwell_s: 1.5,
    sequence: [right, down, left, up], centered: true
  If centered: first offset by half a side (up + left) so the square is centered on
  the plant, run the sequence, then return to center.
- Tello limits: left/right/up/down each need 20-500 cm, so with centered: true,
  side_cm must be >= 40. Validate params at startup. Sequence the moves on the SDK's
  "ok" reply (or on pose convergence), not on fixed sleeps.
- Before PATTERN: check that all four corners (plus margin) are free in the map and
  that the lowest corner stays above a minimum ToF height. If not, shrink the square
  or skip it and record a stationary clip.
- Command arbitration: while PATTERN runs, pause the navigation controller and any
  cmd_vel/rc watchdog so nothing sends rc 0 0 0 0 between discrete moves. Keep the
  Tello's 15 s auto-land keepalive satisfied during VERIFY_TAG, ALIGN and dwells.
- Abort from any state on: low battery (threshold param), command error or timeout,
  lost localization, or operator cancel. Then stop recording, hover, and return to dock
  or land. Emergency stop must always work.

C. Recorder node
- Start/stop services (or driven by the action). Writes an MP4 from the image topic.
- Encode H.264 through ffmpeg (libx264, yuv420p, -movflags +faststart) so it plays in
  browsers; OpenCV's mp4v codec usually won't. Use the measured fps or frame timestamps
  so playback speed is correct.
- Write a JSON sidecar: plant_id, tag_id, mission id, start/end time, duration, frame
  count, dropped frames, drone poses during the recording.
- Optional: a rosbag2 of image + pose + detections over the same window, for debugging.

D. Delivery to the app
- Upload after landing, not during flight, from a separate bridge node, async with
  retries. The flight never waits on the app.
- Send the file over HTTP (multipart POST to a FastAPI endpoint; create one if
  missing, e.g. POST /plants/{plant_id}/videos), then notify over MQTT/websocket with
  metadata + URL. Don't push video files through MQTT.
- The app shows the latest video per plant. Keep local files until the upload is
  confirmed.

E. Testing
- dry_run param: log every Tello command instead of sending it.
- Recorder alone, on a stationary drone: the MP4 plays in Chrome with the right
  duration.
- PATTERN alone, in open space, in front of a hand-held plant tag, at low speed.
- State machine unit tests with a mocked driver: wrong tag ID, tag lost, low battery,
  command timeout.
- Then one full mission: dock -> plant -> pattern -> dock -> video visible in the app.

Rules: don't break the current Publish Point navigation, follow the existing package
structure and naming, put every tunable in YAML, and implement in small steps (A to E),
showing me each step before moving on.
