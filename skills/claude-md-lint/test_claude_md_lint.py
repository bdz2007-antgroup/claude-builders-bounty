"""Exercise the public CLI against isolated, disposable repository fixtures."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

CLI = Path(__file__).with_name("claude_md_lint.py").resolve()
GOOD = "# Project layout\n- src/\nRun `npm run build`, then `make test`.\n"


class LintTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "test repo"
        self.write("CLAUDE.md", GOOD)
        self.write("package.json", '{"scripts":{"build":"do-not-execute"}}')
        self.write("Makefile", "unit test: fixtures\n\t@echo ok\n")

    def write(self, name, text):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    def cli(self, *flags):
        result = subprocess.run(
            [sys.executable, str(CLI), str(self.root), *flags],
            capture_output=True, text=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(result.stderr, "")
        return result.returncode, result.stdout

    def report(self, status=1):
        code, output = self.cli("--json")
        self.assertEqual(code, status, output)
        report = json.loads(output)
        self.assertEqual(report["file"], "CLAUDE.md")
        self.assertEqual(report["errors"] + report["warnings"], len(report["findings"]))
        return report

    def test_valid_including_script(self):
        self.write("CLAUDE.md", GOOD + "Run ./scripts/setup.sh first.\n")
        self.write("scripts/setup.sh", "exit 99\n")
        self.assertEqual(self.report(0)["findings"], [])
        self.assertEqual(self.cli(), (0, "CLAUDE.md: 0 error(s), 0 warning(s)\n"))

    def test_diagnostics_follow_document_order(self):
        self.write("CLAUDE.md", GOOD + "`npm run lint:ci` and `make docs`\n./scripts/lost.sh\n## Project Layout\n")
        report = self.report()
        self.assertEqual((report["errors"], report["warnings"]), (3, 1))
        self.assertEqual([(f["code"], f["line"]) for f in report["findings"]], [
            ("stale-npm", 4), ("stale-make", 4), ("missing-script", 5), ("duplicate-heading", 6),
        ])
        self.assertEqual(len(self.cli()[1].splitlines()), 5)

    def test_no_basics(self):
        self.write("CLAUDE.md", "# Welcome\nNothing here yet.\n")
        self.assertEqual([f["code"] for f in self.report()["findings"]],
                         ["missing-test", "missing-run", "missing-layout"])

    def test_test_does_not_count_as_run(self):
        self.write("CLAUDE.md", "Directory tree\n--------------\n`npm run test`\n")
        self.write("package.json", '{"scripts":{"test":"echo ok"}}')
        self.assertEqual([f["code"] for f in self.report()["findings"]], ["missing-run"])

    def test_length_boundary_and_warning_exit(self):
        text = GOOD + "note\n" * 197
        self.write("CLAUDE.md", text)
        self.assertEqual(self.report(0)["findings"], [])
        self.write("CLAUDE.md", text + "one more\n")
        self.assertEqual(self.report(0)["findings"][0]["code"], "too-long")

    def test_markdown_noise_and_fenced_commands(self):
        self.write("CLAUDE.md", "# Structure\n<!--\nmake obsolete\n-->\nPlease make sure to run:\n"
                   "```sh\n# Structure\npytest && npm run build\n```\n")
        self.assertEqual(self.report(0)["findings"], [])

    def test_monorepo(self):
        self.write("CLAUDE.md", "# Layout\nnpm --prefix web run build:prod\nmake -C api test\n")
        self.write("web/package.json", '{"scripts":{"build:prod":"vite build"}}')
        self.write("api/Makefile", "test:\n\tpytest\n")
        self.assertEqual(self.report(0)["findings"], [])
        self.write("api/Makefile", "only-in-api:\n")
        self.assertEqual(self.report()["findings"][0]["code"], "stale-make")

    def test_no_manifest_and_bad_manifest(self):
        (self.root / "package.json").unlink()
        self.assertEqual(self.report()["findings"][0]["code"], "stale-npm")
        self.write("package.json", "{")
        self.assertEqual(self.report()["findings"][0]["code"], "unreadable")

    def test_cd_is_local_to_the_command(self):
        self.write("CLAUDE.md", "# Repository map\n`cd api && make run`\nmake test\n")
        self.write("api/Makefile", "run:\n\t./server\n")
        self.assertEqual(self.report(0)["findings"], [])

    def test_setext_duplicate_with_unicode_and_bom(self):
        self.write("CLAUDE.md", "\ufeff" + GOOD + "# 一览\n\n一览\n====\n")
        finding, = self.report(0)["findings"]
        self.assertEqual((finding["line"], finding["code"]), (6, "duplicate-heading"))
        self.assertIn("一览", self.cli()[1])

    def test_missing_doc(self):
        (self.root / "CLAUDE.md").unlink()
        self.assertEqual(self.report()["findings"][0]["code"], "missing-file")

    def test_nonlocal_path_is_not_inspected(self):
        (self.root.parent / "outside.sh").touch()
        self.write("CLAUDE.md", GOOD + "./scripts/../../outside.sh\n")
        self.assertEqual(self.report()["findings"][0]["code"], "unreadable")


if __name__ == "__main__":
    unittest.main()
