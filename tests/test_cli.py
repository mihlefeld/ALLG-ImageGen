import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from typer.testing import CliRunner

from cubevis.cli import app


class DrawCommandTest(unittest.TestCase):
    def test_draw_stdout_and_file_with_optional_scramble(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cube.yaml").write_text(
                "name: test\n"
                "def: |\n"
                "  A: (ABC ABD)\n",
                encoding="utf-8",
            )
            vis = root / "vis.yaml"
            vis.write_text(
                "cube: cube.yaml\n"
                "colors: {A: red, B: blue, C: green, D: yellow}\n"
                'svg: "<svg>{{ pieces[\'ABC\'][0] }}</svg>"\n',
                encoding="utf-8",
            )
            runner = CliRunner()

            solved = runner.invoke(app, ["draw", str(vis)])
            self.assertEqual(solved.exit_code, 0, solved.output)
            self.assertEqual(solved.stdout, "<svg>ABC</svg>")

            scrambled = runner.invoke(app, ["draw", str(vis), "--scramble", "A"])
            self.assertEqual(scrambled.exit_code, 0, scrambled.output)
            self.assertEqual(scrambled.stdout, "<svg>ABD</svg>")

            output = root / "drawing.svg"
            written = runner.invoke(
                app, ["draw", str(vis), "-o", str(output), "-s", "A"]
            )
            self.assertEqual(written.exit_code, 0, written.output)
            self.assertEqual(written.stdout, "")
            self.assertEqual(output.read_text(encoding="utf-8"), scrambled.stdout)

    def test_draw_reports_missing_visualizer(self) -> None:
        result = CliRunner().invoke(app, ["draw", "/nonexistent/vis.yaml"])

        self.assertNotEqual(result.exit_code, 0)


if __name__ == "__main__":
    unittest.main()
