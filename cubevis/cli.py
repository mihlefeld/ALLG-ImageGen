import typer
from pathlib import Path

from cubevis.scripts.bin_search_dupes import bin_search_dupes
from cubevis.scripts.combine_scrambles import (combine_scrambles,
                                               write_missing_scrambles)
from cubevis.scripts.full_pipeline import full_pipeline
from cubevis.scripts.images import gen_images
from cubevis.scripts.jsons import gen_jsons
from cubevis.pipeline import SolverJsonMode, run_pipeline
from cubevis.vis import Visualizer

app = typer.Typer()

app.command("full")(full_pipeline)
app.command("jsons")(gen_jsons)
app.command("images")(gen_images)
app.command("write-missing")(write_missing_scrambles)
app.command("combine-missing")(combine_scrambles)
app.command("find-duplicates")(bin_search_dupes)


@app.command("draw")
def draw(
    vis_path: Path,
    output: Path | None = typer.Option(
        None, "--output", "-o", help="Write SVG to this path instead of stdout."
    ),
    scramble: str = typer.Option(
        "", "--scramble", "-s", help="Moves to apply before drawing."
    ),
) -> None:
    """Draw a solved or scrambled puzzle from a visualizer YAML file."""
    svg = Visualizer.from_yaml(vis_path).scramble(scramble, path=output)
    if output is None:
        typer.echo(svg, nl=False)


@app.command("pipeline")
def pipeline(
    entry_path: Path,
    destination: Path,
    solver_json_mode: SolverJsonMode | None = typer.Option(
        None,
        "--solver-json-mode",
        help="When solver.json exists: full, missing (prompt default), or skip.",
    ),
) -> None:
    result = run_pipeline(
        entry_path, destination, solver_json_mode=solver_json_mode
    )
    typer.echo(
        f"Wrote {result.case_count} cases to {result.destination}"
    )



if __name__ == "__main__":
    app()