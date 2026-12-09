import unittest

from pydantic import ValidationError

from cubevis.cube import Cube, cube_from_dict


class CubeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.definition = "A: (ABC ABD)"

    def test_factory_loads_canonical_config_keys(self) -> None:
        cube = cube_from_dict({"name": "test cube", "def": self.definition})

        self.assertEqual(cube.getName(), "test cube")
        self.assertEqual(cube.pieces, {"ABC": ("ABC", 0), "ABD": ("ABD", 0)})

    def test_factory_rejects_missing_or_extra_keys(self) -> None:
        for config in (
            {"def": self.definition},
            {"name": "test cube"},
            {"name": "test cube", "def": self.definition, "extra": True},
        ):
            with self.subTest(config=config), self.assertRaises(ValidationError):
                cube_from_dict(config)

    def test_scramble_resets_and_move_accumulates(self) -> None:
        cube = Cube("test cube", self.definition)

        cube.scramble("A")
        moved = cube.pieces.copy()
        cube.move("A")
        self.assertTrue(cube.is_solved())

        cube.scramble("A")
        self.assertEqual(cube.pieces, moved)
        self.assertIsNone(cube.scramble(""))

    def test_invert_reverses_and_uses_cycle_counts(self) -> None:
        cube = Cube("test cube", self.definition)

        self.assertEqual(cube.invert("A"), "A")
        self.assertTrue(cube.is_solved() is False)
        self.assertEqual(cube._tokenize("A2' A'2"), [("A", -2), ("A", -2)])
        self.assertEqual(cube._invert_tokens([("A", 1)]), [("A", 1)])


if __name__ == "__main__":
    unittest.main()
