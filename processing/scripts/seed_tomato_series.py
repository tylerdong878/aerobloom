"""Make the tomato bed's photos for the local seed, from the TomatoMAP dataset.

TomatoMAP (https://huggingface.co/datasets/Voxel51/tomato-map, CC BY 4.0) photographed
101 tomato plants on a turntable with fixed cameras, from seedling to ripe fruit. This
takes every session of one plant from one camera, so the framing stays the same while
the plant grows. Each photo is cropped to the drone's 960x720, its colour balanced, and
run through the pipeline. Writes:

    app/supabase/seed-media/1/beds/1/tomato-day-NNN.jpg   (days since the first session)
    app/supabase/seed-tomato-series.sql   (the media, inspections and events for them)

    cd processing && uv run python scripts/seed_tomato_series.py

Downloads the dataset's 218 MB index once (to --cache), then just the photos it uses.
What the pipeline found in each photo is kept there too, so a rerun only runs SAM 3 on
photos it hasn't seen. An analysis whose version has changed since is rerun on its own,
on masks rebuilt from the stored outlines rather than SAM 3; --fresh runs the whole
pipeline on every photo instead.
"""

import datetime as dt
import json
import urllib.request
from pathlib import Path
from typing import Annotated

import cv2
import numpy as np
import typer

from aerobloom_processing import masks
from aerobloom_processing.pipeline import _to_plant
from aerobloom_processing.plants import TOMATO
from aerobloom_processing.scene import Scene
from aerobloom_processing.segment import Detection

DATASET = "https://huggingface.co/datasets/Voxel51/tomato-map/resolve/main"
# Plant 78 from the 135-degree camera, turntable at 0 degrees: well framed from seedling
# to ripe fruit, with the pot in view throughout, over 20 sessions in 16 weeks
PLANT_ID, CAMERA, POSE = 78, 3, 1
# The bottom 4:3 of the 1080x1440 portrait: the pot and the canopy over it
CROP = (0, 630, 1080, 1440)
SIZE = (960, 720)
# There's no AprilTag in these photos. The pot's rim is about 200 px across, so a 20 cm
# pot gives this scale: approximate, but the same every time as the camera never moves.
MM_PER_PX = 1.0
# The last session is dated this many days before the reset
LAST_DAYS_AGO = 7

ROOT = Path(__file__).resolve().parents[2]
MEDIA_DIR = ROOT / "app/supabase/seed-media/1/beds/1"
SQL_FILE = ROOT / "app/supabase/seed-tomato-series.sql"
CACHE = Path.home() / ".cache/aerobloom/tomato-map"
# What a cached result depends on besides the pipeline's code
SETTINGS = {
    "plant": [PLANT_ID, CAMERA, POSE],
    "crop": CROP,
    "size": SIZE,
    "scale": MM_PER_PX,
}


class FixedScale(Scene):
    @property
    def mm_per_px(self) -> float:
        return MM_PER_PX


def sessions(index: Path) -> list[tuple[int, dt.date, int, str]]:
    """(days since the first session, date, BBCH stage, file path in the dataset) for
    each of the plant's sessions, oldest first."""
    samples = json.loads(index.read_text())["samples"]
    found = {
        dt.date.fromisoformat(s["capture_datetime"]["$date"][:10]): (
            s["bbch_stage"],
            s["filepath"],
        )
        for s in samples
        if "det" in s.get("tags", [])
        and (s["plant_id"], s["piid"], s["pose_id"]) == (PLANT_ID, CAMERA, POSE)
    }
    first = min(found)
    return [((day - first).days, day, *found[day]) for day in sorted(found)]


def fetch(url: str, path: Path) -> Path:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(url, path)
    return path


def balance(image: np.ndarray) -> np.ndarray:
    """Grey-world white balance on everything but the plant and fruit (the turntable,
    the cabin's frame and glass), since the greenhouse's lamps tint some sessions."""
    scene = Scene(image, TOMATO.prompt)
    background = ~masks.grow(scene.plant_mask | scene.mask_of("tomato"), 10)
    pixels = image[background].astype(np.float64)
    pixels = pixels[(pixels.max(axis=1) < 245) & (pixels.min(axis=1) > 20)]
    mean = pixels.mean(axis=0)
    gains = mean.mean() / mean
    return np.clip(image * gains, 0, 255).astype(np.uint8)


def process(original: Path) -> tuple[bytes, dict]:
    """The cropped, balanced JPEG, and the plants and analyses the pipeline found in it."""
    x0, y0, x1, y1 = CROP
    image = cv2.imread(str(original))[y0:y1, x0:x1]
    image = balance(cv2.resize(image, SIZE, interpolation=cv2.INTER_AREA))
    ok, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 85])
    assert ok
    scene = FixedScale(image, TOMATO.prompt)
    plants = [
        {"outline": _to_plant(d).outline, "confidence": round(d.confidence, 3)}
        for d in scene.plants
    ]
    analyses = {a.key: a.run(scene).model_dump() for a in TOMATO.analyses}
    return jpeg.tobytes(), {"plants": plants, "analyses": analyses}


def rerun_outdated(jpeg: bytes, found: dict) -> bool:
    """Rerun, in `found`, each analysis whose version has changed since it was made,
    without SAM 3: the plants and tomatoes are rebuilt from their stored outlines (the
    tomatoes from Ripeness's), a close match for SAM 3's masks. Whether any changed."""
    outdated = [
        a
        for a in TOMATO.analyses
        if found["analyses"].get(a.key, {}).get("version") != a.version
    ]
    if not outdated:
        return False
    image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    stored = {
        TOMATO.prompt: [(p["outline"], p["confidence"]) for p in found["plants"]],
        "tomato": [
            (r["outline"], 1.0) for r in found["analyses"]["ripeness"]["regions"]
        ],
    }

    def segmenter(_: np.ndarray, prompt: str) -> list[Detection]:
        if prompt not in stored:
            raise typer.BadParameter(
                f"No stored outlines for {prompt!r} to rerun on: use --fresh"
            )
        return [
            Detection(mask=masks.fill(outline, image.shape), confidence=confidence)
            for outline, confidence in stored[prompt]
        ]

    scene = FixedScale(image, TOMATO.prompt, segmenter)
    for a in outdated:
        found["analyses"][a.key] = a.run(scene).model_dump()
    return True


def summary(analyses: dict) -> dict:
    """What to print of a photo's analyses: their metrics, or a palette's main colours."""
    shown = {}
    for key, result in analyses.items():
        if result.get("swatches"):
            main = sorted(result["swatches"], key=lambda k: -result["metrics"][k])[:3]
            shown[key] = [
                f"{result['swatches'][k]['name']} {result['metrics'][k]:.0f}%"
                for k in main
            ]
        else:
            shown[key] = result["metrics"]
    return shown


def sql_json(value: object) -> str:
    return f"$json${json.dumps(value, separators=(',', ':'))}$json$"


def main(
    cache: Annotated[
        Path, typer.Option(help="Where to keep the downloaded index and photos.")
    ] = CACHE,
    fresh: Annotated[
        bool,
        typer.Option(help="Run the pipeline on every photo, ignoring past results."),
    ] = False,
) -> None:
    series = sessions(fetch(f"{DATASET}/samples.json", cache / "samples.json"))
    last = series[-1][0]
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    for old in MEDIA_DIR.glob("tomato-*.jpg"):
        old.unlink()
    rows = []
    for day, date, bbch, filepath in series:
        name = f"tomato-day-{day:03d}.jpg"
        done = cache / "processed" / name
        result_file = done.with_suffix(".json")
        cached = json.loads(result_file.read_text()) if result_file.exists() else None
        if (
            fresh
            or cached is None
            or cached["settings"] != json.loads(json.dumps(SETTINGS))
        ):
            jpeg, found = process(fetch(f"{DATASET}/{filepath}", cache / filepath))
            done.parent.mkdir(parents=True, exist_ok=True)
            done.write_bytes(jpeg)
            result_file.write_text(json.dumps({"settings": SETTINGS, **found}))
        else:
            jpeg, found = done.read_bytes(), cached
            if rerun_outdated(jpeg, found):
                result_file.write_text(json.dumps(found))
        (MEDIA_DIR / name).write_bytes(jpeg)

        plants, analyses = found["plants"], found["analyses"]
        rows.append(
            f"    ({last - day + LAST_DAYS_AGO}, '{name}', {len(jpeg)}, {sql_json(plants)},\n"
            f"     {sql_json(analyses)})"
        )
        typer.echo(
            f"{name}  {date}  BBCH {bbch}  {len(plants)} plants  {summary(analyses)}"
        )

    SQL_FILE.write_text(
        f"""-- Generated by processing/scripts/seed_tomato_series.py: rerun it rather than editing.
--
-- The tomato bed's {len(series)} photos, from seedling to ripe fruit, the oldest
-- {last + LAST_DAYS_AGO} days before the reset. They're every session of plant {PLANT_ID} of TomatoMAP
-- (https://huggingface.co/datasets/Voxel51/tomato-map, CC BY 4.0) from one camera, so the
-- framing stays the same; the plants and analyses are what the pipeline found in them.
-- Canopy area uses a fixed {MM_PER_PX} mm/px, as there's no AprilTag.
-- The files are in seed-media/1/beds/1/, which config.toml uploads on a reset.
with session (days_ago, file, bytes, plants, analyses) as (values
{",\n".join(rows)}
), photo as (
    insert into media (garden_id, kind, bed_id, storage_path, content_type, bytes, width, height,
                       source, captured_at, uploaded_at)
    select b.garden_id, 'bed_photo', b.id, format('%s/beds/%s/%s', b.garden_id, b.id, s.file),
           'image/jpeg', s.bytes, {SIZE[0]}, {SIZE[1]}, s.file,
           now() - make_interval(days => s.days_ago), now() - make_interval(days => s.days_ago)
    from beds b, session s where b.waypoint = 'bed_1'
    returning id, garden_id, bed_id, source, captured_at
), inspection as (
    insert into inspections (garden_id, bed_id, media_id, ts, model, model_version, plant_count, plants,
                             scale_mm_per_px, analyses)
    select p.garden_id, p.bed_id, p.id, p.captured_at + interval '1 second', 'sam3', 'facebook/sam3',
           jsonb_array_length(s.plants::jsonb), s.plants::jsonb, {MM_PER_PX}, s.analyses::jsonb
    from photo p join session s on s.file = p.source
    returning garden_id, bed_id, media_id, ts, plant_count
)
insert into events (garden_id, ts, type, bed_id, actor, detail, result)
select i.garden_id, i.ts, 'inspect', i.bed_id, null,
       format('Photo %s, %s plants', p.source, i.plant_count), 'Inspected'
from inspection i join photo p on p.id = i.media_id;
"""
    )
    typer.echo(f"Wrote {len(series)} photos to {MEDIA_DIR} and {SQL_FILE}")


if __name__ == "__main__":
    typer.run(main)
