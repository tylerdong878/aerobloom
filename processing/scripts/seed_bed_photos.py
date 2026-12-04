"""Make one photo for each of the seed's other beds (the tomato bed has its own series, from
seed_tomato_series.py), from openly licensed photos on Wikimedia Commons.

Each photo is cropped to the drone's 960x720 and run through its plant's pipeline. Writes:

    app/supabase/seed-media/<garden_id>/beds/<bed_id>/<plant>.jpg
    app/supabase/seed-bed-photos.sql   (the media, inspections and events for them)

    cd processing && uv run python scripts/seed_bed_photos.py

Downloads each photo once (to --cache) and keeps what the pipeline found in it there too,
so a rerun only runs SAM 3 on a photo whose settings have changed; --fresh reruns them all.
"""

import json
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

import cv2
import typer
from seed_tomato_series import ROOT, SIZE, sql_json, summary

from aerobloom_processing.pipeline import _to_plant
from aerobloom_processing.plants import plant_type
from aerobloom_processing.scene import Scene

COMMONS = "https://commons.wikimedia.org/wiki/Special:FilePath"
# Wikimedia turns away Python's default User-Agent
USER_AGENT = "aerobloom-seed/1.0 (processing/scripts/seed_bed_photos.py)"
SQL_FILE = ROOT / "app/supabase/seed-bed-photos.sql"
CACHE = Path.home() / ".cache/aerobloom/bed-photos"


@dataclass(frozen=True)
class Photo:
    garden: str
    # The bed's ids in seed.sql, which number the beds in the order it adds them
    garden_id: int
    bed_id: int
    plant: str
    # The Commons file, its author and licence
    file: str
    author: str
    licence: str
    # The part of the photo to keep, as fractions of its width and height (x0, y0, x1, y1),
    # 4:3 so it scales to 960x720 undistorted
    crop: tuple[float, float, float, float]
    # There's no AprilTag in these, so an estimate from the size of the leaves and fruit
    mm_per_px: float
    # Taken by the bed's last finished flight, or else sent from a phone this long ago
    upload_source: str | None = None
    upload_hours_ago: int = 0

    @property
    def name(self) -> str:
        return f"{self.plant}.jpg"

    @property
    def url(self) -> str:
        return f"{COMMONS}/{quote(self.file)}?width=1920"


PHOTOS = (
    Photo(
        "Demo garden",
        1,
        2,
        "basil",
        "Basil in a kitchen garden.jpg",
        "Quadell",
        "CC BY 3.0",
        # A portrait photo: the band across the bush, from its top leaves to the soil
        (0, 0.19, 1, 0.7525),
        0.8,
    ),
    Photo(
        "Demo garden",
        1,
        3,
        "lettuce",
        "Threave Gardens, Salad bed lettuces - geograph.org.uk - 7571925.jpg",
        "Michael Garlick",
        "CC BY-SA 2.0",
        (0.056, 0, 0.944, 1),
        1.5,
    ),
    # The pepper bed's flight was cut short, so someone took this one on their phone
    Photo(
        "Demo garden",
        1,
        4,
        "pepper",
        "Capsicum annuum 003.JPG",
        "H. Zell",
        "CC BY-SA 3.0",
        (0, 0, 1, 1),
        0.8,
        upload_source="IMG_2041.jpg",
        upload_hours_ago=3,
    ),
    # The Balcony has no drone
    Photo(
        "Balcony",
        2,
        5,
        "mint",
        "Mint plants.jpg",
        "NahidHossain",
        "CC BY-SA 4.0",
        (0, 0.25, 1, 0.723),
        0.4,
        upload_source="IMG_0318.jpg",
        upload_hours_ago=26,
    ),
)


def fetch(url: str, path: Path) -> Path:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request) as response:
            path.write_bytes(response.read())
    return path


class FixedScale(Scene):
    def __init__(self, image, plant_prompt, mm_per_px: float):
        super().__init__(image, plant_prompt)
        self._mm_per_px = mm_per_px

    @property
    def mm_per_px(self) -> float:
        return self._mm_per_px


def process(photo: Photo, original: Path) -> tuple[bytes, dict]:
    """The cropped JPEG, and the plants and analyses the pipeline found in it."""
    image = cv2.imread(str(original))
    h, w = image.shape[:2]
    x0, y0, x1, y1 = photo.crop
    image = image[round(y0 * h) : round(y1 * h), round(x0 * w) : round(x1 * w)]
    image = cv2.resize(image, SIZE, interpolation=cv2.INTER_AREA)
    ok, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 85])
    assert ok
    plant = plant_type(photo.plant)
    scene = FixedScale(image, plant.prompt, photo.mm_per_px)
    plants = [
        {"outline": _to_plant(d).outline, "confidence": round(d.confidence, 3)}
        for d in scene.plants
    ]
    analyses = {a.key: a.run(scene).model_dump() for a in plant.analyses}
    return jpeg.tobytes(), {"plants": plants, "analyses": analyses}


def sql_text(value: str | None) -> str:
    return "null" if value is None else "'" + value.replace("'", "''") + "'"


def main(
    cache: Annotated[
        Path, typer.Option(help="Where to keep the downloaded photos and results.")
    ] = CACHE,
    fresh: Annotated[
        bool,
        typer.Option(help="Run the pipeline on every photo, ignoring past results."),
    ] = False,
) -> None:
    rows, credits = [], []
    for photo in PHOTOS:
        settings = {**asdict(photo), "size": SIZE}
        media_dir = (
            ROOT / f"app/supabase/seed-media/{photo.garden_id}/beds/{photo.bed_id}"
        )
        result_file = cache / "processed" / f"{photo.plant}.json"
        done = result_file.with_suffix(".jpg")
        cached = json.loads(result_file.read_text()) if result_file.exists() else None
        if (
            fresh
            or cached is None
            or cached["settings"] != json.loads(json.dumps(settings))
        ):
            original = fetch(photo.url, cache / "originals" / photo.name)
            jpeg, found = process(photo, original)
            done.parent.mkdir(parents=True, exist_ok=True)
            done.write_bytes(jpeg)
            result_file.write_text(json.dumps({"settings": settings, **found}))
        else:
            jpeg, found = done.read_bytes(), cached
        media_dir.mkdir(parents=True, exist_ok=True)
        (media_dir / photo.name).write_bytes(jpeg)

        plants, analyses = found["plants"], found["analyses"]
        rows.append(
            f"    ({sql_text(photo.garden)}, {photo.bed_id}, '{photo.name}', {len(jpeg)}, "
            f"{sql_text(photo.upload_source)}, {photo.upload_hours_ago}, {photo.mm_per_px},\n"
            f"     {sql_json(plants)},\n     {sql_json(analyses)})"
        )
        credits.append(
            f'--   {photo.plant}: "{photo.file}" by {photo.author}, {photo.licence}'
        )
        typer.echo(f"{photo.name}  {len(plants)} plants  {summary(analyses)}")

    SQL_FILE.write_text(
        f"""-- Generated by processing/scripts/seed_bed_photos.py: rerun it rather than editing.
--
-- A photo of each bed but the tomato (seed-tomato-series.sql has its season), cropped to
-- the drone's {SIZE[0]}x{SIZE[1]}; the plants and analyses are what the pipeline found in them.
-- Scales are estimates, as there's no AprilTag. From Wikimedia Commons:
{"\n".join(credits)}
-- The files are in seed-media/<garden_id>/beds/<bed_id>/, which config.toml uploads on a reset.
-- A bed's photo is from its last finished flight; one without is an upload from a phone.
with shot (garden, bed_id, file, bytes, upload_source, hours_ago, mm_per_px, plants, analyses) as (values
{",\n".join(rows)}
), photo as (
    insert into media (garden_id, kind, flight_id, bed_id, marker_id, storage_path, content_type,
                       bytes, width, height, pose, source, captured_at, uploaded_at)
    select b.garden_id, case when f.id is null then 'upload' else 'bed_photo' end::media_kind,
           f.id, b.id, case when f.id is not null then b.marker_id end,
           format('%s/beds/%s/%s', b.garden_id, b.id, s.file), 'image/jpeg', s.bytes, {SIZE[0]}, {SIZE[1]},
           case when f.id is not null
                then json_build_object('x_m', b.x_m, 'y_m', b.y_m, 'z_m', 1.2, 'yaw_deg', 0) end,
           coalesce(s.upload_source, 'marker.jpg'), a.at, a.at
    from shot s
    join gardens g on g.name = s.garden
    join beds b on b.garden_id = g.id and b.id = s.bed_id
    left join lateral (
        select id, reached_target_at from flights
        where bed_id = b.id and status = 'completed' and s.upload_source is null
        order by reached_target_at desc limit 1
    ) f on true,
         lateral (select coalesce(f.reached_target_at + interval '3 seconds',
                                  now() - make_interval(hours => s.hours_ago)) as at) as a
    returning id, garden_id, bed_id, flight_id, source, captured_at
), inspection as (
    insert into inspections (garden_id, bed_id, flight_id, media_id, ts, model, model_version,
                             plant_count, plants, scale_mm_per_px, analyses)
    select p.garden_id, p.bed_id, p.flight_id, p.id, p.captured_at + interval '1 second', 'sam3',
           'facebook/sam3', jsonb_array_length(s.plants::jsonb), s.plants::jsonb, s.mm_per_px,
           s.analyses::jsonb
    from photo p join shot s on s.bed_id = p.bed_id
    returning garden_id, bed_id, media_id, ts, plant_count
)
insert into events (garden_id, ts, type, bed_id, actor, detail, result)
select i.garden_id, i.ts, 'inspect', i.bed_id, null,
       format('Photo %s, %s plants', p.source, i.plant_count), 'Inspected'
from inspection i join photo p on p.id = i.media_id;
"""
    )
    typer.echo(f"Wrote {len(PHOTOS)} photos and {SQL_FILE}")


if __name__ == "__main__":
    typer.run(main)
