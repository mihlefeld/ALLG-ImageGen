import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cubevis.cube import Cube
from cubevis.output import convert_solution
from cubevis.parse import ParsedRecord
from cubevis.pipeline import PipelineConfig, build_outputs, prepare_pipeline, run_pipeline
from cubevis.solver.solver import BatchResult, CaseResult
from cubevis.vis import Visualizer


class PipelineTest(unittest.TestCase):
    def setUp(self) -> None:
        self.cube = Cube("test", "A: (ABC ABD)\nB: (ABC ABE)")
        self.config = PipelineConfig.model_validate(
            {
                "name": "test",
                "puzzle": "config/unused.yaml",
                "metadata": {
                    "trainerTitle": "Test Trainer",
                    "preRotations": [""],
                    "postRotations": [""],
                    "preMoves": [""],
                    "postMoves": [""],
                    "maxAlgsPerRow": 6,
                    "includeName": True,
                    "includeImage": False,
                    "selectionArrayKey": "selection",
                    "timesArrayKey": "times",
                },
                "solver": {
                    "equivalences": "",
                    "prune": 4,
                    "search": 3,
                    "subgroup": "A B\nA",
                    "pre_adjust": "",
                    "post_adjust": "",
                },
                "parser": {
                    "document_format": "allg-csv",
                    "notation": "cleanup",
                    "source_path": "algs.csv",
                },
                "output": {
                    "solution_notation": "cube-notation",
                    "solution_limit": 20,
                },
            }
        )
        self.records = [
            ParsedRecord(
                index=0,
                algset="set",
                group="group",
                name="one",
                algs=["A"],
                parsed_alg="A",
            ),
            ParsedRecord(
                index=1,
                algset="set",
                group="group",
                name="two",
                algs=["B"],
                parsed_alg="B",
            ),
        ]

    def test_prepares_solver_and_rejects_duplicate_setups(self) -> None:
        prepared = prepare_pipeline(self.config, self.cube, self.records)

        self.assertEqual(set(prepared.setups), {"A", "B"})
        self.assertEqual(prepared.batch_input.batching, "auto")
        self.assertEqual(
            [subgroup.subgroup for subgroup in prepared.batch_input.subgroups],
            ["A B", "A"],
        )
        duplicate = self.records + [
            self.records[0].model_copy(update={"name": "duplicate"})
        ]

        with self.assertRaisesRegex(ValueError, "duplicate solver setup"):
            prepare_pipeline(self.config, self.cube, duplicate)

    def test_prepares_solver_with_dynamic_batching_disabled(self) -> None:
        config = self.config.model_copy(
            update={
                "solver": self.config.solver.model_copy(update={"batching": "none"})
            }
        )

        prepared = prepare_pipeline(config, self.cube, self.records)

        self.assertEqual(prepared.batch_input.batching, "none")
        self.assertEqual(prepared.batch_input.to_worker_dict()["batching"], "none")

    def test_maps_reordered_batch_results_by_setup(self) -> None:
        prepared = prepare_pipeline(self.config, self.cube, self.records)
        result = BatchResult(
            cases=[
                CaseResult(index=0, case_num=1, setup="B", solutions=["A B"]),
                CaseResult(index=1, case_num=2, setup="A", solutions=["B A"]),
            ]
        )

        outputs = build_outputs(prepared, result)

        self.assertEqual(outputs["algs_info.json"]["1"]["name"], "one")
        self.assertEqual(outputs["scrambles.json"]["1"], ["A B"])
        self.assertEqual(outputs["scrambles.json"]["2"], ["B A"])
        self.assertNotIn("selected_algsets.json", outputs)

    def test_build_outputs_generates_adjustment_cycles_with_visualizer(self) -> None:
        config = self.config.model_copy(
            update={
                "solver": self.config.solver.model_copy(
                    update={"pre_adjust": "A3", "post_adjust": "A"}
                )
            }
        )
        visualizer = Visualizer.from_dict(
            {
                "colors": {
                    "A": "red",
                    "B": "blue",
                    "C": "green",
                    "D": "yellow",
                    "E": "orange",
                },
                "svg": (
                    "<svg><polygon fill='{{ 'ABC' | sticker_color_hex(0) }}'/>"
                    "<polygon fill='{{ 'ABD' | sticker_color_hex(0) }}'/></svg>"
                ),
            },
            {"name": "test", "def": "A: (ABC ABD)\nB: (ABC ABE)"},
        )
        prepared = prepare_pipeline(config, self.cube, self.records, visualizer)
        result = BatchResult(
            cases=[
                CaseResult(index=0, case_num=1, setup="A", solutions=["A"]),
                CaseResult(index=1, case_num=2, setup="B", solutions=["B"]),
            ]
        )

        outputs = build_outputs(prepared, result)

        self.assertEqual(outputs["u_move.json"], [[0, 1]])

    def test_build_outputs_skips_multiple_or_unequal_adjustments(self) -> None:
        visualizer = Visualizer.from_dict(
            {
                "colors": {
                    "A": "red",
                    "B": "blue",
                    "C": "green",
                    "D": "yellow",
                    "E": "orange",
                },
                "svg": "<svg><polygon fill='{{ 'ABC' | sticker_color_hex(0) }}'/></svg>",
            },
            {"name": "test", "def": "A: (ABC ABD)\nB: (ABC ABE)"},
        )
        result = BatchResult(
            cases=[
                CaseResult(index=0, case_num=1, setup="A", solutions=["A"]),
                CaseResult(index=1, case_num=2, setup="B", solutions=["B"]),
            ]
        )

        for pre, post in (("A B", "A B"), ("A", "B")):
            with self.subTest(pre=pre, post=post):
                config = self.config.model_copy(
                    update={
                        "solver": self.config.solver.model_copy(
                            update={"pre_adjust": pre, "post_adjust": post}
                        )
                    }
                )
                prepared = prepare_pipeline(
                    config, self.cube, self.records, visualizer
                )

                self.assertNotIn("u_move.json", build_outputs(prepared, result))

    def test_build_outputs_warns_and_skips_failed_move_cycles(self) -> None:
        visualizer = Visualizer.from_dict(
            {
                "colors": {
                    "A": "red",
                    "B": "blue",
                    "C": "green",
                },
                "svg": "<svg><polygon fill='{{ 'ABC' | sticker_color_hex(0) }}'/></svg>",
            },
            {"name": "test", "def": "A: (ABC)\nB: (ABC)"},
        )
        result = BatchResult(
            cases=[
                CaseResult(index=0, case_num=1, setup="A", solutions=["A"]),
                CaseResult(index=1, case_num=2, setup="B", solutions=["B"]),
            ]
        )
        config = self.config.model_copy(
            update={
                "solver": self.config.solver.model_copy(
                    update={"pre_adjust": "A", "post_adjust": "A"}
                )
            }
        )
        prepared = prepare_pipeline(config, self.cube, self.records, visualizer)

        with patch.object(
            visualizer,
            "move_cycles",
            side_effect=ValueError("move does not preserve the SVG sticker set"),
        ):
            with self.assertWarnsRegex(
                RuntimeWarning,
                "could not create u_move.json",
            ):
                outputs = build_outputs(prepared, result)

        self.assertNotIn("u_move.json", outputs)

    def test_rejects_missing_unknown_and_repeated_solver_setups(self) -> None:
        prepared = prepare_pipeline(self.config, self.cube, self.records)
        bad_results = (
            BatchResult(
                cases=[
                    CaseResult(index=0, case_num=1, setup="A", solutions=["A"]),
                    CaseResult(index=1, case_num=2, setup="unknown", solutions=["B"]),
                ]
            ),
            BatchResult(
                cases=[
                    CaseResult(index=0, case_num=1, setup="A", solutions=["A"]),
                    CaseResult(index=1, case_num=2, setup="A", solutions=["A"]),
                ]
            ),
        )

        for result in bad_results:
            with self.subTest(result=result), self.assertRaises(ValueError):
                build_outputs(prepared, result)

    def test_exports_duplicate_case_placeholder_when_setup_is_missing(self) -> None:
        prepared = prepare_pipeline(self.config, self.cube, self.records)
        result = BatchResult(
            cases=[
                CaseResult(index=0, case_num=1, setup="A", solutions=["A"]),
            ]
        )

        with self.assertWarnsRegex(
            RuntimeWarning,
            "solver omitted setups",
        ):
            outputs = build_outputs(prepared, result)

        self.assertEqual(
            outputs["scrambles.json"]["2"], ["error duplicate case"]
        )
        self.assertEqual(
            outputs["algs_info.json"]["2"]["s"], "error duplicate case"
        )
        solver_cases = outputs["solver.json"]["cases"]
        self.assertEqual(
            solver_cases[-1]["setup"], "error duplicate case"
        )
        self.assertEqual(
            solver_cases[-1]["solutions"], ["error duplicate case"]
        )

    def test_exports_placeholder_when_case_has_no_solution(self) -> None:
        prepared = prepare_pipeline(self.config, self.cube, self.records)
        result = BatchResult(
            cases=[
                CaseResult(index=0, case_num=1, setup="A", solutions=[]),
                CaseResult(index=1, case_num=2, setup="B", solutions=[""]),
            ]
        )

        outputs = build_outputs(prepared, result)

        self.assertEqual(
            outputs["scrambles.json"]["1"], ["error duplicate case"]
        )
        self.assertEqual(
            outputs["algs_info.json"]["1"]["s"], "error duplicate case"
        )
        self.assertEqual(
            outputs["scrambles.json"]["2"], ["error duplicate case"]
        )

    def test_solution_converters_preserve_legacy_transformations(self) -> None:
        self.assertEqual(
            convert_solution("skewb-trainer", "r l B b"),
            "R L U B",
        )
        self.assertEqual(
            convert_solution("sq1-standard", "U D T U' t"),
            "4,3 / -4,-1 / 0,1",
        )
        self.assertEqual(
            convert_solution("5x5-trainer", "U rur2 lul U"),
            "r U2 r' l' U l",
        )

    def test_run_pipeline_writes_complete_outputs_without_selected_algsets(
        self,
    ) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cube.yaml").write_text(
                "name: test\ndef: |\n  A: (ABC ABD)\n  B: (ABC ABE)\n",
                encoding="utf-8",
            )
            (root / "algs.csv").write_text(
                "Algset,Group,Name,Algs\nset,group,one,A\n",
                encoding="utf-8",
            )
            config = self.config.model_dump(mode="json")
            config["puzzle"] = str(root / "cube.yaml")
            config["parser"]["source_path"] = str(root / "algs.csv")
            entry = root / "pipeline.yaml"
            entry.write_text(json.dumps(config), encoding="utf-8")

            def runner(batch_input, **_kwargs):
                return BatchResult(
                    num_states=1,
                    cases=[
                        CaseResult(
                            index=0,
                            case_num=1,
                            setup="A",
                            solutions=["B"],
                        )
                    ],
                )

            destination = root / "output"
            destination.mkdir()
            (destination / "selected_algsets.json").write_text(
                '{"set": true}', encoding="utf-8"
            )
            (destination / "u_move.json").write_text("[]", encoding="utf-8")
            result = run_pipeline(entry, destination, runner=runner)

            self.assertEqual(result.case_count, 1)
            filenames = {path.name for path in result.output_paths}
            self.assertEqual(
                filenames,
                {
                    "metadata.json",
                    "algs_info.json",
                    "groups_info.json",
                    "algsets_info.json",
                    "scrambles.json",
                    "solver.json",
                },
            )
            self.assertFalse((destination / "selected_algsets.json").exists())
            self.assertFalse((destination / "u_move.json").exists())

    def test_missing_mode_solves_only_empty_cases(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cube.yaml").write_text(
                "name: test\ndef: |\n  A: (ABC ABD)\n  B: (ABC ABE)\n",
                encoding="utf-8",
            )
            (root / "algs.csv").write_text(
                "Algset,Group,Name,Algs\n"
                "set,group,one,A\n"
                "set,group,two,B\n",
                encoding="utf-8",
            )
            config = self.config.model_dump(mode="json")
            config["puzzle"] = str(root / "cube.yaml")
            config["parser"]["source_path"] = str(root / "algs.csv")
            entry = root / "pipeline.yaml"
            entry.write_text(json.dumps(config), encoding="utf-8")
            destination = root / "output"
            destination.mkdir()
            existing = BatchResult(
                num_states=2,
                cases=[
                    CaseResult(0, 1, "A", ["A B"]),
                    CaseResult(1, 2, "B", []),
                ],
            )
            (destination / "solver.json").write_text(
                json.dumps(existing.to_dict()), encoding="utf-8"
            )
            received_solves: list[str] = []

            def runner(batch_input, **_kwargs):
                received_solves.append(batch_input.solve)
                return BatchResult(
                    cases=[
                        CaseResult(0, 1, "B", ["B A"]),
                    ]
                )

            run_pipeline(
                entry,
                destination,
                runner=runner,
                solver_json_mode="missing",
            )

            self.assertEqual(len(received_solves), 1)
            self.assertIn("B", received_solves[0])
            self.assertNotIn("A", received_solves[0])
            merged = json.loads((destination / "solver.json").read_text())
            self.assertEqual(
                [case["solutions"] for case in merged["cases"]],
                [["A B"], ["B A"]],
            )

    def test_prompt_defaults_to_missing_and_skips_solver_if_nothing_is_missing(
        self,
    ) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cube.yaml").write_text(
                "name: test\ndef: |\n  A: (ABC ABD)\n  B: (ABC ABE)\n",
                encoding="utf-8",
            )
            (root / "algs.csv").write_text(
                "Algset,Group,Name,Algs\n"
                "set,group,one,A\n"
                "set,group,two,B\n",
                encoding="utf-8",
            )
            config = self.config.model_dump(mode="json")
            config["puzzle"] = str(root / "cube.yaml")
            config["parser"]["source_path"] = str(root / "algs.csv")
            entry = root / "pipeline.yaml"
            entry.write_text(json.dumps(config), encoding="utf-8")
            destination = root / "output"
            destination.mkdir()
            original_json = json.dumps(
                BatchResult(
                    num_states=2,
                    cases=[
                        CaseResult(0, 1, "A", ["A B"]),
                        CaseResult(1, 2, "B", ["B A"]),
                    ],
                ).to_dict()
            )
            solver_json = destination / "solver.json"
            solver_json.write_text(original_json, encoding="utf-8")

            def unexpected_runner(*_args, **_kwargs):
                self.fail("solver should not run when every case has solutions")

            with patch("cubevis.pipeline.Prompt.ask", return_value="m") as prompt:
                run_pipeline(entry, destination, runner=unexpected_runner)

            prompt.assert_called_once()
            self.assertEqual(prompt.call_args.kwargs["default"], "m")
            self.assertEqual(solver_json.read_text(encoding="utf-8"), original_json)

            with patch("cubevis.pipeline.Prompt.ask") as prompt:
                run_pipeline(
                    entry,
                    destination,
                    runner=unexpected_runner,
                    solver_json_mode="skip",
                )
            prompt.assert_not_called()
            self.assertEqual(solver_json.read_text(encoding="utf-8"), original_json)

            full_solves: list[str] = []

            def full_runner(batch_input, **_kwargs):
                full_solves.append(batch_input.solve)
                return BatchResult(
                    cases=[
                        CaseResult(0, 1, "A", ["A B"]),
                        CaseResult(1, 2, "B", ["B A"]),
                    ]
                )

            run_pipeline(
                entry,
                destination,
                runner=full_runner,
                solver_json_mode="full",
            )
            self.assertEqual(len(full_solves), 1)
            self.assertIn("A", full_solves[0])
            self.assertIn("B", full_solves[0])


if __name__ == "__main__":
    unittest.main()
