# processing/

Measures plants in drone photos and videos. Runs on recorded footage, no drone needed.

## Setup

```bash
cd processing
uv sync
```

Plants are found with [SAM 3](https://huggingface.co/facebook/sam3), whose weights are
gated. Once per machine:

1. Accept the licence on the model page (log in to Hugging Face first).
2. Create a read token at https://huggingface.co/settings/tokens, then `uv run hf auth login`.

The first run downloads about 3.5 GB. It runs on an NVIDIA GPU, an Apple Silicon GPU, or
(slowly) the CPU.

## Running

```bash
uv run aerobloom-processing analyse --plant tomato ../drone/media
uv run aerobloom-processing analyse --plant tomato flight.mp4 bed1.jpg -o results.json
uv run aerobloom-processing analyse --help
uv run pytest                     # no SAM 3 or photos needed
```

Without `--plant`, photos are analysed as `other`: canopy area and leaf colour only.
Videos are analysed one frame a second (`--interval` to change it).

## How it works

Each bed grows one **plant type**, and the plant type decides which **analyses** its photos
get. An analysis is one measurement, written once and reused by any plant type:

| Analysis | Measures | Gets it |
| --- | --- | --- |
| `CanopyArea` | the plant's area in cm², against the AprilTag | every plant |
| `LeafColour` | the leaves' colours: each band of hue's share of the leaves, with the colour it was | every plant; fruit and flowers are cut out of the leaves |
| `Ripeness` | fruit counted by stage: green, ripening, ripe; each fruit's share turned from green, and for tomatoes its USDA grade (green, breaker, turning, pink, light red, red) | tomato, strawberry, pepper |
| `FruitSize` | the visible fruit's average diameter in cm, against the AprilTag | tomato, strawberry, pepper |
| `FruitCount` | fruit counted, for fruit picked green | cucumber, zucchini, bean (pods) |

For each photo:

1. **Calibrate** (`calibration.py`). The drone lines up on the plant's AprilTag before
   taking photos, so the tag is in view. Its known size (150 mm) gives the scale in
   mm per pixel, and its white margin is a reference for correcting colour casts. A margin
   that is overexposed, or too coloured to be white paper, isn't used for colour.
2. **Segment** (`segment.py`). SAM 3 finds things by name. The whole plant is `"plant"`:
   naming the species backfires, since `"tomato plant"` finds the tomatoes.
3. **Measure**. Each analysis reads what it needs from the shared `Scene` (masks, scale,
   colour-corrected pixels). SAM 3 runs once per prompt however many analyses ask for it.

Ripeness follows the USDA's colour classes for tomatoes (how much of the surface has turned
from green), grouped into three stages a gardener acts on. Strawberries are ripe once three
quarters red, as the USDA grades them; peppers count yellow as turned, since some ripen
yellow, and are "coloured" once nearly all of them has turned. Only the side facing the
camera is seen, so a stage is "as seen from the drone". The same goes for `FruitCount`:
leaves hide some fruit, so it's a count to compare between flights, not the plant's total.

Fruit only counts when it touches a plant, give or take 3 % of the photo's longer side
(about 3 cm in the drone's photos), since SAM 3 can leave a fruit and its stalk out of the
plant. That keeps fruit hanging below the leaves and leaves out a basket of picked fruit or
another bed in the background. For demos with fruit props and no plant,
`analyse_frame(frame, plant, fruit_anywhere=True)` counts fruit anywhere in the photo (the
backend's `AEROBLOOM_DEMO_PROPS=1`).

The results on a bed's page in the dashboard, right after a real drone flight: the
drone's photo with 2 ripe fruit found, next to the bed's soil moisture and analysis history.

![A bed's page in the dashboard: the inspection photo, plants found, soil moisture, canopy area, leaf colour and ripeness](../docs/images/app-bed-page.jpg)

## How it fits in

```
drone ──photos──► backend ──► processing ──results──► backend ──► dashboard
```

The backend calls this package as a library and serves the plant catalog to the
dashboard. Each analysis in it describes its results (metric labels, units, how to show
them), so the dashboard draws any analysis without knowing it. Everything goes through
`pipeline.analyse_frame()` (or `run()` / `iter_results()`), so the CLI, the backend and a
future ROS node share one code path.

```python
from pathlib import Path

from aerobloom_processing import PLANT_TYPES, run

inspection = run([Path("flight.mp4")], PLANT_TYPES["tomato"])
inspection.model_dump_json()
```

## Layout

```
src/aerobloom_processing/
  plants.py       the plant catalog: each plant type and its analyses
  analyses/       one module per analysis; base.py is what they share
  scene.py        one photo prepared once for every analysis: masks, scale, colours
  calibration.py  the AprilTag: scale and white reference
  segment.py      SAM 3: find things in a frame by name
  masks.py        combining masks and tracing outlines
  models.py       pydantic results: the contract with the backend and dashboard
  pipeline.py     entry point: media in, results out
  frames.py       photos and videos -> frames
  cli.py          Typer CLI, a thin wrapper over pipeline
tests/            unit tests on synthetic photos, with SAM 3 faked
```

## Extending

- **A new plant type:** add it to `PLANT_TYPES` in `plants.py`, with the analyses it should
  get (the generic ones by default).
- **A new analysis:** subclass `analyses.base.Analysis` (a key, labels, its metrics, and
  `run(scene)`), then add it to the plant types that want it. Pass what differs between
  plants (such as the fruit to look for) to its constructor. If a metric's colour means
  something, add a `--viz-<analysis>-<metric>` token to the dashboard's `globals.css`.
- **Changing an analysis:** bump its `version` when results would differ from before.
