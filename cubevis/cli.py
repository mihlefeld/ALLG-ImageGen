import typer
from pathlib import Path

from cubevis.scripts.bin_search_dupes import bin_search_dupes
from cubevis.scripts.combine_scrambles import (combine_scrambles,
                                               write_missing_scrambles)
from cubevis.scripts.full_pipeline import full_pipeline
from cubevis.scripts.images import gen_images
from cubevis.scripts.jsons import gen_jsons
from cubevis.pipeline import run_pipeline

app = typer.Typer()

app.command("full")(full_pipeline)
app.command("jsons")(gen_jsons)
app.command("images")(gen_images)
app.command("write-missing")(write_missing_scrambles)
app.command("combine-missing")(combine_scrambles)
app.command("find-duplicates")(bin_search_dupes)


@app.command("pipeline")
def pipeline(entry_path: Path, destination: Path) -> None:
    result = run_pipeline(entry_path, destination)
    typer.echo(
        f"Wrote {result.case_count} cases to {result.destination}"
    )



if __name__ == "__main__":
    app()