# processing/

Vision pipeline and plant health model. Runs on recorded footage, no drone needed.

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
uv run aerobloom-processing analyse ../drone/media
uv run aerobloom-processing analyse flight.mp4 bed1.jpg -o results.json
uv run aerobloom-processing analyse --help
```

## How it fits in

```
drone ──footage + telemetry──► backend ──► processing ──results──► backend ──► dashboard
```

The backend stores the raw footage and calls this package as a library, so old flights
can be reprocessed when the model improves. Everything goes through
`pipeline.run()` (or `iter_results()` / `analyse_frame()`), so the CLI, the backend and a
future ROS node share one code path.

```python
from aerobloom_processing import run

inspection = run([Path("flight.mp4")])
inspection.model_dump_json()
```

## Layout

```
src/aerobloom_processing/
  models.py     pydantic results: the contract with the backend and dashboard
  pipeline.py   entry point: media in, InspectionResult out
  frames.py     photos and videos -> frames
  segment.py    find plants with SAM 3, prompted with "plant"
  health.py     stress score from leaf colour
  cli.py        Typer CLI, a thin wrapper over pipeline
```

## Extending

## Stress score

Each plant gets a `stress` from 0 (healthy) to 1 (severe): the share of its lit pixels
that are yellow or brown instead of green, doubled, so a plant that's half discoloured
scores 1. Shadows and glare are skipped. It's a stand-in for a trained model: it catches
yellowing and browning, not wilting. A frame's `stress` is its plants' stress weighted by
size. The thresholds are constants at the top of `health.py`.

## Extending

- **Health and species:** a trained model would replace `health.stress_score()`. Each
  detected plant has a mask (`segment.Detection`); `pipeline._to_plant()` is where
  per-plant models go.
- **Drone telemetry:** `FrameMeta` already has optional height and attitude fields for
  the ROS side to fill in.
