"""Command line interface: a thin wrapper over the pipeline."""

from pathlib import Path
from typing import Annotated

import typer

from .models import FrameResult, InspectionResult
from .pipeline import iter_results
from .plants import OTHER, PLANT_TYPES

app = typer.Typer(
    help="Plant analysis for drone photos and videos.", no_args_is_help=True
)


def _known_plant(key: str) -> str:
    if key not in PLANT_TYPES:
        raise typer.BadParameter(f"{key!r} isn't one of {', '.join(PLANT_TYPES)}.")
    return key


@app.callback()
def _main() -> None:
    # Having a callback keeps `analyse` a named subcommand, so more commands can be added later.
    pass


@app.command()
def analyse(
    inputs: Annotated[
        list[Path],
        typer.Argument(exists=True, help="Photos, videos or folders of them."),
    ],
    plant: Annotated[
        str,
        typer.Option(
            callback=_known_plant,
            help=f"What's growing, which decides the analyses: {', '.join(PLANT_TYPES)}.",
        ),
    ] = OTHER.key,
    output: Annotated[
        Path | None,
        typer.Option(
            "--output", "-o", dir_okay=False, help="Write the full results as JSON."
        ),
    ] = None,
    interval: Annotated[
        float, typer.Option(min=0.01, help="Seconds of video between analysed frames.")
    ] = 1.0,
) -> None:
    """Find the plants in each frame and measure them."""
    results = []
    try:
        for result in iter_results(inputs, PLANT_TYPES[plant], interval):
            results.append(result)
            typer.echo(_describe(result))
    except ValueError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(code=1) from error

    inspection = InspectionResult(frames=results)
    typer.echo(f"\n{len(inspection.frames)} frames, {inspection.plant_count} plants")
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(inspection.model_dump_json(indent=2))
        typer.echo(f"results: {output}")


def _describe(result: FrameResult) -> str:
    where = Path(result.meta.source).name
    if result.meta.time_s is not None:
        where += f" @ {result.meta.time_s:.1f}s"
    count = len(result.plants)
    lines = [f"{where}: {count} {'plant' if count == 1 else 'plants'}"]
    for key, analysis in result.analyses.items():
        measured = ", ".join(
            f"{name} {value:g}"
            for name, value in analysis.metrics.items()
            if value is not None
        )
        lines.append(f"  {key}: {measured or analysis.note}")
    return "\n".join(lines)
