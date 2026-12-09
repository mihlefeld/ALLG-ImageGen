from pathlib import Path
from queue import Empty, Queue
import re
import sys
from threading import Thread
import time

from cubevis.cube import FTO
import jinja2
cube = FTO()
pieces = cube.pieces

colors = {
    "white": "#fafafa",
    "ignore": "#777",
    "black": "#222",
    "lightblue": "#A0CBE8",
    "blue": "#4E79A7",
    "red": "#E15759",
    "pink": "#FF9D9A",
    "beige": "#f4f3aa",
    "yellow": "#F1CE63",
    "green": "#59A14F",
    "lightgreen": "#8CD17D",
    "purple": "#B07AA1",
    "orange": "#F28E2B",
}

stickers_to_colors = {
    "R": colors["red"],
    "B": colors["blue"],
    "G": colors["green"],
    "Y": colors["yellow"],
    "P": colors["purple"],
    "Z": colors["ignore"],
    "O": colors["orange"],
    "W": colors["white"],
}

def read_scrambles(scrambles: Queue[str]) -> None:
    while True:
        try:
            scramble = input("Scramble (Enter to reset): ")
        except EOFError:
            return
        except (OSError, UnicodeError) as error:
            print(f"Input error: {error}", file=sys.stderr, flush=True)
            return
        scrambles.put(scramble.strip())


def watch_template() -> None:
    """Render template edits and entered scrambles until Ctrl+C is pressed."""
    project_dir = Path(__file__).resolve().parent
    template_path = project_dir / "l6x.svg.jinja"
    output_path = project_dir / "render.svg"
    environment = jinja2.Environment(
        loader=jinja2.FileSystemLoader(project_dir),
        autoescape=False,
        cache_size=0,
        undefined=jinja2.StrictUndefined,
    )
    scrambles: Queue[str] = Queue()
    Thread(target=read_scrambles, args=(scrambles,), daemon=True).start()
    last_modified = None
    last_error = None
    needs_render = True
    while True:
        try:
            scramble = scrambles.get_nowait()
        except Empty:
            scramble = None
        if scramble is not None:
            previous_pieces = cube.pieces.copy()
            try:
                for move in scramble.split():
                    match = re.fullmatch(r"(\d?[A-Za-z]+)[\d']*", move)
                    if match is None or match[1] not in cube.moves:
                        raise ValueError(f"Invalid move: {move!r}")
                cube.scramble(scramble)
            except (ValueError, KeyError) as error:
                cube.pieces.clear()
                cube.pieces.update(previous_pieces)
                print(f"Scramble error: {error}", file=sys.stderr, flush=True)
            else:
                needs_render = True
        try:
            modified = template_path.stat().st_mtime_ns
            needs_render = needs_render or modified != last_modified
            last_modified = modified
            if needs_render:
                template = environment.get_template(template_path.name)
                rendered = template.render(
                    colors=colors,
                    stickers_to_colors=stickers_to_colors,
                    pieces=cube.pieces,
                )
                output_path.write_text(rendered, encoding="utf-8")
                needs_render = False
                print(f"Rendered {output_path.name}", flush=True)
        except (
            jinja2.TemplateError,
            OSError,
            ValueError,
            TypeError,
            LookupError,
            ArithmeticError,
        ) as error:
            needs_render = True
            message = f"Render error: {error}"
            if message != last_error:
                print(message, file=sys.stderr, flush=True)
            last_error = message
        else:
            last_error = None
        time.sleep(0.25)


if __name__ == "__main__":
    try:
        watch_template()
    except KeyboardInterrupt:
        print("\nStopped watching.")