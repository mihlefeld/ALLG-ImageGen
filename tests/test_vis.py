import unittest
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from pydantic import ValidationError

from cubevis.vis import Visualizer, VisualizerConfig


class VisualizerTest(unittest.TestCase):
    def test_all_configured_visualizers_render_without_mutation(self) -> None:
        config_root = Path(__file__).parents[1] / "config"
        visualizer_paths = sorted(config_root.glob("*/*/vis.yaml"))

        self.assertEqual(len(visualizer_paths), 35)
        for path in visualizer_paths:
            with self.subTest(path=path.relative_to(config_root)):
                visualizer = Visualizer.from_yaml(path)
                solved_pieces = visualizer.cube.pieces.copy()
                move = next(iter(visualizer.cube.moves))

                solved_svg = visualizer.scramble("")
                moved_svg = visualizer.scramble(move)
                inverse_svg = visualizer.inverse(move)

                self.assertIn("<svg", solved_svg)
                self.assertIn("<polygon", solved_svg)
                self.assertIn("<svg", moved_svg)
                self.assertIn("<svg", inverse_svg)
                self.assertEqual(visualizer.cube.pieces, solved_pieces)

    def test_fto_ll_rendering_matches_legacy_geometry_and_colors(self) -> None:
        root = Path(__file__).parents[1]
        visualizer = Visualizer.from_yaml(root / "config/FTO/LL/vis.yaml")
        expected_hashes = {
            "": "200717f84c34e8042030dccc8b388caed30b6cb9775d4dc6ced0d476a2ac8476",
            "R": "37bf81c08dbe535ff4d237068e152436026c00e135166585acb76626d1fe9663",
            "R'": "ba7e7211d236f53f166063c941011b027057f8374e335cfb4203291a630fd89b",
        }

        for moves, expected in expected_hashes.items():
            with self.subTest(moves=moves):
                root = ElementTree.fromstring(visualizer.scramble(moves))
                polygons = [
                    [element.attrib["fill"], element.attrib["points"]]
                    for element in root
                    if element.tag.endswith("polygon")
                ]
                actual = hashlib.sha256(
                    json.dumps(polygons, separators=(",", ":")).encode()
                ).hexdigest()
                self.assertEqual(actual, expected)

    def test_fto_l3t_generates_known_u_move_cycles(self) -> None:
        root = Path(__file__).parents[1]
        visualizer = Visualizer.from_yaml(root / "config/FTO/L3T/vis.yaml")

        self.assertEqual(
            visualizer.move_cycles("U"),
            [
                [0, 7, 14],
                [1, 8, 15],
                [2, 9, 16],
                [3, 10, 17],
                [4, 11, 18],
                [5, 12, 19],
                [6, 13, 20],
                [24, 26, 28],
                [25, 27, 29],
            ],
        )

    def test_render_accepts_custom_sticker_color_filter(self) -> None:
        visualizer = Visualizer.from_dict(
            {
                "colors": {"A": "red", "B": "blue", "C": "green"},
                "svg": "<svg>{{ 'AB' | sticker_color_hex(0) }}</svg>",
            },
            {"name": "test", "def": "A: (AB AC)"},
        )

        self.assertEqual(
            visualizer.render(sticker_color_hex=lambda position, index: (
                f"{position}-{index}"
            )),
            "<svg>AB-0</svg>",
        )

    def test_standalone_visualizer_loads_relative_cube_path(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cube.yaml").write_text(
                "name: test\n"
                "def: |\n"
                "  A: (ABC ABD)\n",
                encoding="utf-8",
            )
            (root / "vis.yaml").write_text(
                "cube: cube.yaml\n"
                "colors: {A: red, B: blue, C: green, D: yellow}\n"
                "svg: \"{{ colors[pieces['ABC'][0][0]] | to_hex }}\"\n",
                encoding="utf-8",
            )

            visualizer = Visualizer.from_yaml(root / "vis.yaml")

            self.assertEqual(visualizer.scramble(""), "#E15759")
            self.assertEqual(visualizer.scramble("A"), "#E15759")

    def test_scrambling_does_not_mutate_configured_cube(self) -> None:
        visualizer = Visualizer.from_dict(
            {
                "colors": {"A": "red", "B": "blue", "C": "green", "D": "yellow"},
                "svg": "{{ 'ABC' | sticker_color_hex(0) }}",
            },
            {"name": "test", "def": "A: (ABC ABD)"},
        )

        solved_pieces = visualizer.cube.pieces.copy()
        visualizer.scramble("A")

        self.assertEqual(visualizer.cube.pieces, solved_pieces)

    def test_piece_override_changes_current_piece(self) -> None:
        visualizer = Visualizer.from_dict(
            {
                "colors": {"A": "red", "B": "blue", "C": "green", "D": "yellow"},
                "piece_overrides": {"ABC": "black"},
                "svg": "{{ 'ABC' | sticker_color_hex(0) }}",
            },
            {"name": "test", "def": "A: (ABC ABD)"},
        )

        self.assertEqual(visualizer.scramble(""), "#222")
        self.assertEqual(visualizer.scramble("A"), "#E15759")

    def test_to_hex_uses_gray_and_supports_deprecated_ignore(self) -> None:
        self.assertEqual(Visualizer.to_hex("gray"), "#777")
        self.assertEqual(Visualizer.to_hex("ignore"), "#777")

    def test_configuration_is_strictly_validated(self) -> None:
        with self.assertRaises(ValidationError):
            VisualizerConfig.model_validate(
                {
                    "colors": {"A": "not-a-color"},
                    "svg": "<svg/>",
                    "unknown": True,
                }
            )
        with self.assertRaises(ValidationError):
            VisualizerConfig.model_validate({"colors": {}, "svg": " "})


if __name__ == "__main__":
    unittest.main()
