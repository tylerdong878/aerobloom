# AeroBloom

Semi-autonomous plant monitoring and irrigation for small-scale and community gardens.
EECE 4791 capstone, Northeastern University, advised by Prof. Ostadabbas.

## The problem

Home gardening returns roughly $600 of produce a year on a $70 investment (National
Gardening Association), but only with consistent attention. The market splits at the
extremes: consumer smart planters run $125–$900 plus subscriptions and handle a single
pot on a timer, while agricultural drones run $18,000–$60,000 and are built for acreage.
Nothing sits in between at consumer scale.

## The system

Three subsystems, deliberately loosely coupled.

![The web app and the backend in the middle; the laptop ground station and its Tello on one side, the Caretaker on the other, and what passes between them](docs/images/system-overview.png)

**The Inspector** — a DJI Tello flies to each plant and photographs it, so its growth,
leaf colour and ripeness can be measured. No payload, no onboard compute: it captures and
moves, and a laptop running ROS 2 does the rest. The laptop places the drone on a map made
from an iPhone LiDAR scan with AprilTags (RTAB-Map and tag sightings on the Tello's own
odometry), plans 3D paths with A*, and runs each inspection: fly to the plant's tag, film
a square around the plant with a photo at each corner, fly back to the dock and land. The
photos upload to the dashboard during the flight.

![A real inspection: the drone lining up on the apple's tag, next to the laptop's map, camera and inspector at the same moment](docs/images/real-inspection.jpg)

**The Caretaker** — an ESP32-S3 reads soil moisture, light and air temperature/humidity,
sends them to the backend, and runs a peristaltic pump when the backend says to: when the
soil is dry, on a schedule, or on request. If it can't reach the backend, it waters dry
soil on its own by its real-time clock. Solar powered with a battery for overnight. It
operates independently and never waits on a drone inspection.

**The Manager** — a web dashboard tying both together: live sensor readings, the drone's
camera, SAM 3 plant measurements over time, watering and flight schedules, and controls to
send the drone to a bed or water it now.

Autonomy, as built: rather than an AI model flying the drone, mapping and localization are
their own layer, and a fixed inspection sequence with safety checks flies on top of that
map. A person or a schedule starts each flight, and the pilot can take over at any time.

## Layout

This is a monorepo. All subsystems are versioned together, so a commit that changes the
app and the processing API stays consistent, and nobody has to chase which repo holds
the current version. The top-level folders map onto the sub-teams, so people mostly stay
in their own directory and merge conflicts stay rare.

```
drone/         flight control, perception, ground station
monitoring/    ESP32 firmware, sensor drivers, pump control
app/           web dashboard frontend and backend
processing/    vision pipeline and plant analyses
sim/           flight simulator and mock drone interface
hardware/      bill of materials (schematics and PCB files to come)
docs/          design documents and specs
```

`processing/` is separate from `drone/` on purpose. `drone/` talks to the Tello — flight
commands, video stream. `processing/` holds the vision pipeline and the plant analyses, so
it can be developed and tested against recorded footage with no drone connected. That
matters when a battery gives you about thirteen minutes.

`sim/` is separate from `drone/` for the same reason in reverse. `drone/` is code that
runs against real hardware; `sim/` is test scaffolding. If the mock lived inside `drone/`
people would import it by accident and nobody would be sure whether a test passed
against the real interface or the fake one.

Each folder has its own README covering what it does and how to run it.

## Getting started

Clone, then read the README in whichever subsystem you're working on. To see the whole
system working with no hardware, start with "The whole system on the sim" in
`sim/README.md`: a simulated garden with sensors, watering and seasons, the drone flying
the real ROS stack to inspect it, and the real dashboard. To fly the real drone, start with
`drone/ros2_ws/README.md` and its "Checklist for a real inspection".
