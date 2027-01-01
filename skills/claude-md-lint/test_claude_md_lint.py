import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from claude_md_lint import lint


class LinterTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.doc = self.root / "CLAUDE.md"

    def write(self, text):
        self.doc.write_text(text, encoding="utf-8")

    def codes(self):
        return [f["code"] for f in lint(self.root)]

    def cli(self, *args):
        script = Path(__file__).with_name("claude_md_lint.py")
        return subprocess.run([sys.executable, str(script), str(self.root), *args],
                              capture_output=True, text=True, timeout=10)

    def test_valid_commands_and_fenced_comments(self):
        (self.root / "package.json").write_text('{"scripts":{"test:unit":"exit 1"}}')
        (self.root / "Makefile").write_text("build serve: src\n\t@false\n")
        (self.root / "scripts").mkdir()
        (self.root / "scripts/dev.sh").write_text("exit 1")
        self.write("## Directory Structure\n~~~sh\n# Setup\nnpm run test:unit\n"
                   "make serve && ./scripts/dev.sh\n~~~\n## Setup\n")
        self.assertEqual(self.codes(), [])

    def test_all_stale_locations(self):
        self.write("# Layout\npytest\ncargo run\nnpm run a && make zip\n./scripts/gone.py.\n")
        rows = lint(self.root)
        self.assertEqual([(f["code"], f["line"]) for f in rows],
                         [("stale-npm", 4), ("stale-make", 4), ("stale-path", 5)])

    def test_prose_and_hidden_scripts(self):
        self.write("# Layout\nPlease make sure to use npm test and npm start.\n"
                   "./scripts/.missing\n")
        self.assertEqual(self.codes(), ["stale-path"])

    def test_no_commands_or_layout(self):
        self.write("## Tests\nSome tests.\n## Run\n")
        self.assertEqual(self.codes(), ["missing-test", "missing-build", "missing-layout"])

    def test_invalid_package_and_fake_target(self):
        (self.root / "package.json").write_text("{bad")
        (self.root / "Makefile").write_text("test := hi\n# test:\n")
        self.write("# Layout\nnpm run x\nnpm run y\nmake test\ncargo build\n")
        self.assertEqual(self.codes(), ["invalid-manifest", "stale-make", "missing-test"])

    def test_bloat_boundary_and_warning_exit(self):
        self.write("# Layout\npytest\ncargo run\n" + "\n" * 197)
        self.assertEqual(self.codes(), [])
        self.write(self.doc.read_text() + "## LAYOUT ##\n")
        result = self.cli("--json")
        self.assertEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        self.assertEqual((report["errors"], report["warnings"]), (0, 2))
        self.assertEqual(self.codes(), ["duplicate-heading", "long-file"])

    def test_absent_and_unreadable(self):
        self.assertEqual(self.codes(), ["missing-file"])
        self.doc.write_bytes(b"\xff")
        self.assertEqual(self.codes(), ["unreadable"])

    def test_script_path_must_be_a_file_inside_scripts(self):
        (self.root / "scripts").mkdir()
        self.write("## Project layout\npython -m unittest\n./scripts/../CLAUDE.md\n")
        self.assertEqual(self.codes(), ["stale-path", "missing-build"])

    def test_cli_output_and_exit_code(self):
        self.write("# Layout\npytest\ncargo run\nnpm run removed\n")
        result = self.cli("--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        self.assertEqual(json.loads(result.stdout)["findings"][0]["line"], 4)
        self.assertIn("CLAUDE.md:4: error [stale-npm]", self.cli().stdout)


if __name__ == "__main__":
    unittest.main()
