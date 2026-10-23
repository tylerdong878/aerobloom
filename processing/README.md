# processing/

Vision pipeline and plant health model. Runs on recorded footage, no drone needed.

Point it at photos, videos or folders (like `drone/media/`) and it picks the useful
frames, finds the plants in each, scores how healthy their foliage looks, and writes a
report.

## Setup

Runs directly on the host (Fedora, Windows, Mac) with [uv](https://docs.astral.sh/uv/);
no distrobox needed, since it never opens an OpenCV window.

```bash
cd processing
uv sync
```

## Running

```bash
uv run aerobloom-process ../drone/media                 # everything the drone recorded
uv run aerobloom-process flight.mp4 bed1.jpg -o reports/bed1
uv run aerobloom-process ../drone/media --interval 0.5  # more frames per second of video
```

Open `index.html` in the report folder (default `processing/reports/<time>/`, not
committed). Frames are sorted worst first.

| File | What it is |
|---|---|
| `index.html` | Every analysed frame with its plants outlined and scored |
| `frames/*.jpg` | Annotated frames: plants outlined green / orange / red by health, yellowing tinted yellow, background dimmed |
| `report.json` | Everything, for the dashboard: per-frame cover and score, per-plant metrics |
| `plants.csv` | One row per plant, for spreadsheets |

## How it works

1. **Frames.** Photos are used as-is. Videos give the sharpest frame from each second
   (`--interval`), skipping motion-blurred frames (`--min-sharpness`) and near-copies of
   the last frame kept, which happen while hovering (`--dedupe`).
2. **Plants.** Green foliage is found by hue and excess green (ExG). Large solid green
   areas are lawn and reported as ground cover, not plants (`--max-plant-area`). What's
   left is grouped into plants; specks smaller than `--min-plant-area` are ignored.
3. **Health.** Each plant's leaves are split into green, yellow (chlorosis: an early sign
   of water, nitrogen or light stress) and brown. Yellow only counts where it borders
   green leaf, so paths and yellow objects next to a plant don't. Score =
   `100 × green / (green + 1.5 × yellow)`: **80+ healthy, 60–80 watch, under 60
   stressed**. Brown is reported but not scored, since colour can't tell a dead leaf from
   the soil between leaves. Mean VARI and ExG (RGB vegetation indices) are in the report
   too.

The Tello only has a colour camera, so there's no NIR for NDVI. This is a heuristic
baseline with no training data, meant to be replaced or backed by a trained model.

## Limits

Known from testing on the sim garden and lab footage:

- **Green objects count as plants** (a green bottle in the lab, for example). Colour can't tell plastic from leaves.
- **Lawn and crops are hard to separate** at oblique angles. Lawn strips cut off by paths can show up as plants, and a dense crop bed that touches the lawn can be lumped in with it. Top-down or close views of beds work best; for a close-up where one plant fills the frame, raise `--max-plant-area`.
- **Yellow flowers and fruit read as yellowing**, and red/purple foliage isn't recognised as plant at all.
- **Warm indoor light** shifts colours; `--white-balance` corrects it.
- Thresholds are tuned on synthetic images and the sim, not yet on real garden footage.

Next step: record real footage of the garden beds, then move plant finding to a trained
segmentation model on the ground-station GPU, keeping the scoring and reports.

## Layout

```
src/aerobloom_processing/frames.py   photos/videos -> frames worth analysing
src/aerobloom_processing/plants.py   plant segmentation and health scoring
src/aerobloom_processing/report.py   annotated frames, JSON/CSV/HTML
src/aerobloom_processing/cli.py      aerobloom-process command
tests/                               synthetic images and videos (uv run pytest)
```
