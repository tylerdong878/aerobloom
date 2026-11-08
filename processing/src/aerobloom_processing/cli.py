"""Command line interface: a thin wrapper over the pipeline."""

from pathlib import Path
from typing import Annotated

import typer

from .models import FrameResult, InspectionResult
from .pipeline import iter_results
from .segment import DEFAULT_PROMPT

app = typer.Typer(help="Plant health analysis for drone photos and videos.", no_args_is_help=True)


@app.callback()
def _main() -> None:
    # Having a callback keeps `analyse` a named subcommand, so more commands can be added later.
    pass


@app.command()
def analyse(
    inputs: Annotated[
        list[Path], typer.Argument(exists=True, help="Photos, videos or folders of them.")
    ],
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", dir_okay=False, help="Write the full results as JSON."),
    ] = None,
    interval: Annotated[
        float, typer.Option(min=0.01, help="Seconds of video between analysed frames.")
    ] = 1.0,
    prompt: Annotated[
        str, typer.Option(help='What to look for, such as "plant" or "tomato plant".')
    ] = DEFAULT_PROMPT,
) -> None:
    """Find the plants in each frame."""
    results = []
    try:
        for result in iter_results(inputs, interval, prompt):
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
    found = f"{where}: {count} {'plant' if count == 1 else 'plants'}"
    return found if result.stress is None else f"{found}, stress {result.stress:.2f}"
