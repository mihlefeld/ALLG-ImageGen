import unittest

from cubevis.cube import FTO, Pyraminx, SquareOne, ThreeByThree
from cubevis.notation import convert_notation, notation_names


class NotationRegistryTest(unittest.TestCase):
    def test_registers_planned_notations(self) -> None:
        self.assertEqual(
            notation_names(),
            (
                "cleanup",
                "fto-bracket",
                "identity",
                "pyraminx-bracket",
                "sq1-slash",
            ),
        )

    def test_cleanup_preserves_legacy_normalization(self) -> None:
        cube = ThreeByThree()

        self.assertEqual(
            convert_notation("cleanup", "R3 R4' (R) U2 R'", cube),
            "R' R4 R U2 R'",
        )
        self.assertEqual(
            convert_notation("cleanup", '"R U R\'"', cube),
            "R U R'",
        )

    def test_pyraminx_bracket_notation_preserves_rotations(self) -> None:
        self.assertEqual(
            convert_notation(
                "pyraminx-bracket",
                "[b] [b'] [r] [r'] [l] [l'] U",
                Pyraminx(),
            ),
            "z z' x x' xl xl' U",
        )

    def test_fto_bracket_notation_preserves_legacy_orbit_conversion(self) -> None:
        self.assertEqual(
            convert_notation(
                "fto-bracket",
                "(U) {U,R} r2' BR' r U r' BR r U' r",
                FTO(),
            ),
            "U y er eBR' er eU er' eBR er eU' er",
        )

    def test_square_one_slash_notation_preserves_legacy_output(self) -> None:
        self.assertEqual(
            convert_notation(
                "sq1-slash",
                "1,0 / -3,0 / 3,0 / -1,-1 / -2,1 / 3,0 / -1,0",
                SquareOne(),
            ),
            "u s u3' s u3 s u' d' s u2' d s u3 s u'",
        )
        self.assertEqual(
            convert_notation(
                "sq1-slash",
                "[B B] / -3,0 / 3,3 / 0,-3 /",
                SquareOne(),
            ),
            "s u3' s u3 d3 s d3' s",
        )

    def test_square_one_rejects_non_slash_notation(self) -> None:
        with self.assertRaisesRegex(ValueError, "expected Square-1"):
            convert_notation("sq1-slash", "10 W' M' u' U -10", SquareOne())


if __name__ == "__main__":
    unittest.main()
