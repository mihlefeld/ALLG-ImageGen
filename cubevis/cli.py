import typer
from pathlib import Path

from cubevis.pipeline import SolverJsonMode, run_pipeline
from cubevis.vis import Visualizer

app = typer.Typer()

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
    destination: Path | None = typer.Argument(
        None,
        help="Output directory. Defaults to the pipeline's destination.",
    ),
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