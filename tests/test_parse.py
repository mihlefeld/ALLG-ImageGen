import csv
import logging
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import ValidationError

from cubevis.cube import Cube
from cubevis.parse import Parser, ParserConfig


class ParserTest(unittest.TestCase):
    def setUp(self) -> None:
        self.cube = Cube(
            "test",
            "\n".join(
                (
                    "A: (ABC ABD)",
                    "B: (ABC ABE)",
                    "x: (ABC ABD)",
                )
            ),
        )

    def write_csv(self, root: Path, rows: list[tuple[str, str, str, str]]) -> Path:
        path = root / "algs.csv"
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("Algset", "Group", "Name", "Algs"))
            writer.writerows(rows)
        return path

    def test_groups_duplicate_rows_and_preserves_first_occurrence(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_csv(
                root,
                [
                    ("set", "group", "same", "A\nA2"),
                    ("set2", "group", "other", "A"),
                    ("set", "group", "same", "B\nA"),
                ],
            )
            parser = Parser(
                self.cube.clone(),
                {
                    "document_format": "allg-csv",
                    "notation": "cleanup",
                    "source_path": "algs.csv",
                    "refrot": {
                        "rotsets": [["", "x", "A"]],
                        "reference": "ABC",
                    },
                },
                base_path=root,
            )

            records = parser.parse()

            self.assertEqual([record.index for record in records], [0, 1])
            self.assertEqual(records[0].algs, ["A", "A2", "B", "A"])
            self.assertEqual(records[0].parsed_alg, "A x")
            self.assertIsNone(records[0].svg)

    def test_algsets_filters_shared_documents(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_csv(
                root,
                [
                    ("selected", "group", "one", "A"),
                    ("other", "group", "two", "B"),
                ],
            )
            parser = Parser(
                self.cube.clone(),
                {
                    "document_format": "allg-csv",
                    "notation": "cleanup",
                    "source_path": "algs.csv",
                    "algsets": ["selected"],
                },
                base_path=root,
            )

            records = parser.parse()

            self.assertEqual([record.algset for record in records], ["selected"])

        with self.assertRaises(ValidationError):
            ParserConfig.model_validate(
                {
                    "document_format": "allg-csv",
                    "notation": "cleanup",
                    "source_path": "algs.csv",
                    "algsets": [],
                }
            )

        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_csv(root, [("selected", "group", "one", "A")])
            parser = Parser(
                self.cube.clone(),
                {
                    "document_format": "allg-csv",
                    "notation": "cleanup",
                    "source_path": "algs.csv",
                    "algsets": ["missing"],
                },
                base_path=root,
            )

            with self.assertRaisesRegex(ValueError, "missing configured algsets"):
                parser.parse()

    def test_reference_override_is_selected_by_algset(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_csv(root, [("special", "group", "case", "B")])
            parser = Parser(
                self.cube.clone(),
                {
                    "document_format": "allg-csv",
                    "notation": "cleanup",
                    "source_path": "algs.csv",
                    "refrot": {
                        "rotsets": [["", "B"]],
                        "reference": "ABC",
                        "overrides": {"special": "ABE"},
                    },
                },
                base_path=root,
            )

            self.assertEqual(parser.parse()[0].parsed_alg, "B B")

    def test_skewb_reader_selects_non_h_s_line_without_changing_algs(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_csv(root, [("set", "group", "case", "S A\nH B\nA")])
            parser = Parser(
                self.cube.clone(),
                {
                    "document_format": "allg-csv-skewb",
                    "notation": "cleanup",
                    "source_path": "algs.csv",
                    "refrot": None,
                },
                base_path=root,
            )

            record = parser.parse()[0]

            self.assertEqual(record.parsed_alg, "A")
            self.assertEqual(record.algs, ["S A", "H B", "A"])

    def test_rejects_unregistered_names_and_raises_when_all_records_are_skipped(
        self,
    ) -> None:
        with self.assertRaises(ValidationError):
            ParserConfig.model_validate(
                {
                    "document_format": "unknown",
                    "notation": "cleanup",
                    "source_path": "algs.csv",
                }
            )

        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_csv(root, [("set", "group", "case", "A")])
            parser = Parser(
                self.cube.clone(),
                {
                    "document_format": "allg-csv",
                    "notation": "cleanup",
                    "source_path": "algs.csv",
                    "refrot": {
                        "rotsets": [["B"]],
                        "reference": "ABC",
                    },
                },
                base_path=root,
            )

            with self.assertLogs("cubevis.parse", logging.ERROR):
                with self.assertRaisesRegex(ValueError, "no valid algorithms"):
                    parser.parse()

    def test_rejects_unknown_reference_rotation_moves(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_csv(root, [("set", "group", "case", "A")])
            parser = Parser(
                self.cube.clone(),
                {
                    "document_format": "allg-csv",
                    "notation": "cleanup",
                    "source_path": "algs.csv",
                    "refrot": {
                        "rotsets": [["unknown"]],
                        "reference": "ABC",
                    },
                },
                base_path=root,
            )

            with self.assertRaisesRegex(ValueError, "unknown move"):
                parser.parse()


if __name__ == "__main__":
    unittest.main()
