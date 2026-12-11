from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal
from xml.etree import ElementTree

import yaml
from jinja2 import Environment, StrictUndefined
from pydantic import BaseModel, ConfigDict, Field, field_validator

from cubevis.cube import Cube, CubeConfig

ColorName = Literal[
    "white",
    "gray",
    "ignore",
    "black",
    "lightblue",
    "blue",
    "red",
    "pink",
    "beige",
    "yellow",
    "green",
    "lightgreen",
    "purple",
    "orange",
]

COLOR_HEX: dict[ColorName, str] = {
    "white": "#fafafa",
    "gray": "#777",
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


class VisualizerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cube: str | CubeConfig | None = None
    svg: str = Field(min_length=1)
    colors: dict[str, ColorName]
    piece_overrides: dict[str, ColorName] = Field(default_factory=dict)
    pre_moves: str = ""
    post_moves: str = ""

    @field_validator("colors")
    @classmethod
    def validate_colors(cls, colors: dict[str, ColorName]) -> dict[str, ColorName]:
        invalid_faces = [face for face in colors if len(face) != 1 or not face.isalpha()]
        if invalid_faces:
            raise ValueError(f"colors keys must be face letters: {invalid_faces!r}")
        return colors

    @field_validator("svg")
    @classmethod
    def validate_svg(cls, svg: str) -> str:
        if not svg.strip():
            raise ValueError("svg must not be blank")
        return svg


class Visualizer:
    def __init__(
        self,
        config: VisualizerConfig | dict[str, Any] | str | Path,
        cube: Cube | dict[str, Any] | CubeConfig | str | Path | None = None,
    ) -> None:
        config_path: Path | None = None
        if isinstance(config, (str, Path)):
            config_path = Path(config)
            config = _load_yaml_mapping(config_path)
        self.config = (
            config
            if isinstance(config, VisualizerConfig)
            else VisualizerConfig.model_validate(config)
        )
        cube_source = cube if cube is not None else self.config.cube
        if cube is None and config_path is not None and isinstance(cube_source, str):
            configured_path = Path(cube_source)
            if not configured_path.is_absolute():
                cube_source = config_path.parent / configured_path
        if cube_source is None:
            raise ValueError("a cube configuration or cube YAML path is required")
        self.cube = self._load_cube(cube_source)
        self._validate_cube_colors()
        self._environment = Environment(undefined=StrictUndefined)
        self._environment.filters["to_hex"] = self.to_hex

    @classmethod
    def from_yaml(
        cls,
        path: str | Path,
        cube_path: str | Path | None = None,
    ) -> "Visualizer":
        path = Path(path)
        return cls(path, cube_path)

    @classmethod
    def from_dict(
        cls,
        config: dict[str, Any],
        cube: Cube | dict[str, Any] | CubeConfig | str | Path | None = None,
    ) -> "Visualizer":
        return cls(VisualizerConfig.model_validate(config), cube)

    @staticmethod
    def _load_cube(
        cube: Cube | dict[str, Any] | CubeConfig | str | Path,
    ) -> Cube:
        if isinstance(cube, Cube):
            return cube
        if isinstance(cube, CubeConfig):
            return Cube.from_dict(cube.model_dump(by_alias=True))
        if isinstance(cube, dict):
            return Cube.from_dict(cube)
        return Cube.from_yaml(cube)

    def _validate_cube_colors(self) -> None:
        faces = {
            character
            for piece in self.cube.pieces
            for character in piece
            if character.isalpha()
        }
        missing = sorted(faces - self.config.colors.keys())
        if missing:
            raise ValueError(f"colors mapping is missing cube faces: {missing!r}")

    @staticmethod
    def to_hex(color: ColorName) -> str:
        try:
            return COLOR_HEX[color]
        except KeyError as exc:
            raise ValueError(f"unknown color name: {color!r}") from exc

    def render(
        self,
        cube: Cube | None = None,
        sticker_color_hex: Callable[[str, int], str] | None = None,
    ) -> str:
        rendered_cube = (cube or self.cube).clone()
        environment = self._environment.overlay()
        sticker_color = self._sticker_color_filter(rendered_cube)
        environment.filters["sticker_color"] = sticker_color
        environment.filters["sticker_color_hex"] = (
            sticker_color_hex
            if sticker_color_hex is not None
            else lambda position, sticker_index: self.to_hex(
                sticker_color(position, sticker_index)
            )
        )
        environment.filters["has_sticker"] = self._has_sticker_filter(
            rendered_cube
        )
        template = environment.from_string(self.config.svg)
        return template.render(
            pieces=rendered_cube.pieces,
            colors=self.config.colors,
        )

    def scramble(self, moves: str, path: str | Path | None = None) -> str:
        cube = self.cube.clone()
        cube.scramble(
            " ".join(
                move
                for move in (self.config.pre_moves, moves, self.config.post_moves)
                if move
            )
        )
        svg = self.render(cube)
        if path is not None:
            Path(path).write_text(svg, encoding="utf-8")
        return svg

    def inverse(self, moves: str, path: str | Path | None = None) -> str:
        return self.scramble(self.cube.clone().invert(moves), path)

    def move_cycles(self, moves: str) -> list[list[int]]:
        before_cube = self._scrambled_cube("")
        after_cube = self._scrambled_cube(moves)
        before = self._polygon_fills(
            self.render(before_cube, self._sticker_ids(before_cube)),
            "before",
        )
        after = self._polygon_fills(
            self.render(after_cube, self._sticker_ids(after_cube)),
            "after",
        )
        if Counter(before) != Counter(after):
            raise ValueError(
                f"move {moves!r} does not preserve the SVG sticker set"
            )

        sources_by_id: dict[str, list[int]] = {}
        for source, sticker_id in enumerate(before):
            sources_by_id.setdefault(sticker_id, []).append(source)
        destination_by_source: dict[int, int] = {}
        for destination, sticker_id in enumerate(after):
            sources = sources_by_id[sticker_id]
            if len(sources) == 1:
                source = sources[0]
            elif destination in sources:
                source = destination
            else:
                raise ValueError(
                    f"move {moves!r} produces ambiguous duplicate SVG fill"
                )
            destination_by_source[source] = destination
        cycles: list[list[int]] = []
        visited: set[int] = set()
        for start in range(len(before)):
            if start in visited:
                continue
            cycle: list[int] = []
            current = start
            while current not in visited:
                visited.add(current)
                cycle.append(current)
                current = destination_by_source[current]
            if len(cycle) > 1:
                cycles.append(cycle)
        return cycles

    def _scrambled_cube(self, moves: str) -> Cube:
        cube = self.cube.clone()
        cube.scramble(
            " ".join(
                move
                for move in (self.config.pre_moves, moves, self.config.post_moves)
                if move
            )
        )
        return cube

    @staticmethod
    def _polygon_fills(svg: str, description: str) -> list[str]:
        try:
            root = ElementTree.fromstring(svg)
        except ElementTree.ParseError as exc:
            raise ValueError(f"invalid {description} SVG") from exc
        fills = [
            element.attrib["fill"]
            for element in root.iter()
            if element.tag.endswith("polygon") and "fill" in element.attrib
        ]
        if not fills:
            raise ValueError(f"{description} SVG contains no polygon fills")
        return fills

    @staticmethod
    def _sticker_ids(cube: Cube) -> Callable[[str, int], str]:
        physical_stickers = sorted(
            {
                (piece, sticker_index)
                for piece, _ in cube.pieces.values()
                for sticker_index, character in enumerate(piece)
                if character.isalpha()
            }
        )
        colors = {
            sticker: f"#{0x100000 + index:06x}"
            for index, sticker in enumerate(physical_stickers)
        }

        def sticker_id(position: str, sticker_index: int) -> str:
            try:
                piece, orientation = cube.pieces[position]
            except KeyError as exc:
                raise ValueError(f"unknown cube position: {position!r}") from exc
            faces = [character for character in piece if character.isalpha()]
            if not 0 <= sticker_index < len(faces):
                raise ValueError(
                    f"sticker index {sticker_index} is invalid for position {position!r}"
                )
            source_index = (sticker_index - orientation) % len(faces)
            return colors[piece, source_index]

        return sticker_id

    def _sticker_color_filter(self, cube: Cube):
        def sticker_color(position: str, sticker_index: int) -> ColorName:
            try:
                piece, orientation = cube.pieces[position]
            except KeyError as exc:
                raise ValueError(f"unknown cube position: {position!r}") from exc

            faces = "".join(character for character in piece if character.isalpha())
            if not faces:
                raise ValueError(f"piece at {position!r} has no colored faces")
            if not 0 <= sticker_index < len(faces):
                raise ValueError(
                    f"sticker index {sticker_index} is invalid for position {position!r}"
                )

            source_index = (sticker_index - orientation) % len(faces)
            face = faces[source_index]
            remaining_faces = "".join(sorted(
                character for index, character in enumerate(faces)
                if index != source_index
            ))
            sticker = face + remaining_faces
            override = self.config.piece_overrides.get(sticker)
            if piece[-1].isnumeric():
                override = self.config.piece_overrides.get(
                    sticker + piece[-1], override
                )
            if override is not None:
                return override
            return self.config.colors[face]

        return sticker_color

    @staticmethod
    def _has_sticker_filter(cube: Cube):
        def has_sticker(position: str, sticker_index: int) -> bool:
            try:
                piece, _ = cube.pieces[position]
            except KeyError:
                return False
            faces = [character for character in piece if character.isalpha()]
            return 0 <= sticker_index < len(faces)

        return has_sticker

def scramble_with_yaml_vis(vis_path, scramble, output):
    vis = Visualizer.from_yaml(vis_path)
    with open(output, "w") as file:
        file.write(vis.scramble(scramble))

def visualizer_from_yaml(
    path: str | Path, cube_path: str | Path | None = None
) -> Visualizer:
    return Visualizer.from_yaml(path, cube_path)


def visualizer_from_dict(
    config: dict[str, Any],
    cube: Cube | dict[str, Any] | CubeConfig | str | Path | None = None,
) -> Visualizer:
    return Visualizer.from_dict(config, cube)


def _load_yaml_mapping(path: Path) -> dict[str, Any]:
    try:
        with path.open(encoding="utf-8") as stream:
            data = yaml.safe_load(stream)
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"YAML must contain a mapping: {path}")
    return data
