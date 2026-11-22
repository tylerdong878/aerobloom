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

**The Inspector** — a DJI Tello flies over the garden and photographs each plant, so its
growth, leaf colour and ripeness can be measured. No payload, no onboard compute. It captures and moves; everything
else happens off board.

**The Caretaker** — an ESP32-S3 reads soil moisture and nutrients, light, and air
temperature/humidity, and drives a peristaltic pump on soil-dryness thresholds, on a
schedule, or on request. Solar powered with a battery for overnight. It operates
independently and never waits on a drone inspection.

**The Manager** — a web dashboard tying both together: live sensor readings, camera
view, plant measurements over time, and controls to request an inspection or trigger watering.

Autonomy target is VSLAM for mapping the space with an AI layer planning flights over
that map. Fallbacks are marker-based navigation with a PID controller, or a hybrid where
the fast control loop runs classically and AI handles the slower judgement calls.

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
hardware/      schematics, PCB files, bill of materials
docs/          design documents, diagrams, reports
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
the real ROS stack to inspect it, and the real dashboard.
