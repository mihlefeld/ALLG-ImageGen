import unittest
from pathlib import Path
from xml.etree import ElementTree

import yaml

from cubevis.colorizer.utils import get_colorizer
from cubevis.vis import Visualizer


VISUALIZERS = {
    "Megaminx": {
        "Full": "Megaminx",
        "LL": "Megaminx-LL",
        "OLL": "Megaminx-OLL",
        "ZBLS": "Megaminx-ZBLS",
        "WV": "Megaminx-WV",
    },
    "Pyraminx": {"Full": "Pyraminx"},
    "Skewb": {"Full": "Skewb", "L2L": "Skewb-L2L"},
    "5x5": {
        "Full": "5x5",
        "L2E": "5x5-L2E",
        "Hoya": "5x5-Hoya",
    },
    "3x3": {
        "Full": "3x3",
        "LL": "3x3-LL",
        "OLL": "3x3-OLL",
        "CMLL": "3x3-CMLL",
        "ZBLS": "3x3-ZBLS",
        "EFSO": "3x3-EFSO",
        "CFSO": "3x3-CFSO",
        "CFSP": "3x3-CFSP",
        "EFSP": "3x3-EFSP",
        "FSO": "3x3-FSO",
        "FSP": "3x3-FSP",
    },
    "2x2": {"Full": "2x2", "LL": "2x2-LL"},
    "FTO": {
        "Full": "FTO",
        "L3T": "FTO-L3T",
        "L3C": "FTO-L3C",
        "L6X": "FTO-L6X",
        "LT": "FTO-LT",
        "LL": "FTO-LL",
        "BTLT": "FTO-BTLT",
        "FTLT": "FTO-FTLT",
        "LBT": "FTO-LBT",
    },
    "Square-1": {"Full": "Square-1", "OBL": "Square-1-OBL"},
}


def polygons(svg: str):
    root = ElementTree.fromstring(svg)
    return [
        tuple(element.attrib.items())
        for element in root
        if element.tag.endswith("polygon")
    ]


class VisualizerMigrationTest(unittest.TestCase):
    def test_all_configs_match_legacy_for_every_move(self) -> None:
        config_root = Path(__file__).parents[1] / "config"
        for puzzle_name, visualizers in VISUALIZERS.items():
            puzzle_path = config_root / puzzle_name / "puzzle.yaml"
            puzzle_config = yaml.safe_load(puzzle_path.read_text(encoding="utf-8"))
            for visualizer_name, registry_name in visualizers.items():
                with self.subTest(visualizer=registry_name):
                    legacy = get_colorizer(registry_name)
                    migrated = Visualizer.from_yaml(
                        config_root / puzzle_name / visualizer_name / "vis.yaml"
                    )
                    self.assertEqual(puzzle_config["name"], legacy.cube.getName())
                    self.assertEqual(puzzle_config["def"], legacy.cube.mdefs)

                    cases = [""] + [
                        move + suffix
                        for move in legacy.cube.moves
                        for suffix in ("", "'")
                    ]
                    for moves in cases:
                        if puzzle_name == "Square-1":
                            legacy.cube.reset()
                            legacy.cube.move(
                                " ".join((legacy.pre_moves, moves)).strip()
                            )
                            legacy_svg = legacy.create_svg()
                        else:
                            legacy_svg = legacy.scramble(moves)
                        self.assertEqual(
                            polygons(legacy_svg),
                            polygons(migrated.scramble(moves)),
                            msg=f"{registry_name} differs for {moves!r}",
                        )


if __name__ == "__main__":
    unittest.main()
