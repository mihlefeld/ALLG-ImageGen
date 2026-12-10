import unittest
from pathlib import Path

import yaml

from cubevis.parse import ParserConfig


ROOT = Path(__file__).parents[1]


class PipelineConfigTest(unittest.TestCase):
    def test_all_trainer_pipelines_are_complete(self) -> None:
        paths = sorted((ROOT / "config").glob("*/*/pipeline.yaml"))

        self.assertEqual(len(paths), 44)
        for path in paths:
            with self.subTest(path=path.relative_to(ROOT)):
                config = yaml.safe_load(path.read_text(encoding="utf-8"))

                self.assertTrue(config["name"])
                self.assertTrue((ROOT / config["puzzle"]).is_file())
                if config.get("vis") is not None:
                    self.assertTrue((ROOT / config["vis"]).is_file())

                metadata = config["metadata"]
                self.assertEqual(
                    set(metadata),
                    {
                        "trainerTitle",
                        "preRotations",
                        "postRotations",
                        "preMoves",
                        "postMoves",
                        "maxAlgsPerRow",
                        "includeName",
                        "includeImage",
                        "selectionArrayKey",
                        "timesArrayKey",
                    },
                )
                self.assertTrue(metadata["trainerTitle"])

                parser_config = ParserConfig.model_validate(config["parser"])
                self.assertTrue(parser_config.algsets)
                self.assertTrue(parser_config.source_path)
                self.assertIn("pre_adjust", config["solver"])
                self.assertIn("post_adjust", config["solver"])
                self.assertIn("output", config)


if __name__ == "__main__":
    unittest.main()
