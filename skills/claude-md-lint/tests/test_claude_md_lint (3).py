"""Tests for claude-md-lint. Run with: python3 -m unittest discover -s tests -v"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "claude_md_lint.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

sys.path.insert(0, str(ROOT))
import claude_md_lint as lint  # noqa: E402


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
    )


def codes(report: dict) -> list[str]:
    return [item["code"] for item in report["findings"]]


class CleanRepoTest(unittest.TestCase):
    def test_clean_repo_has_no_findings_and_exits_zero(self):
        report = lint.lint(FIXTURES / "clean")
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["summary"]["errors"], 0)
        self.assertEqual(run_cli(str(FIXTURES / "clean")).returncode, 0)


class StaleCommandTest(unittest.TestCase):
    def setUp(self):
        self.report = lint.lint(FIXTURES / "stale")
        self.stale = [f for f in self.report["findings"] if f["code"] == "stale_command"]
        self.messages = " | ".join(f["message"] for f in self.stale)

    def test_unknown_npm_script_is_flagged(self):
        self.assertIn("npm run lint", self.messages)

    def test_unknown_make_target_is_flagged(self):
        self.assertIn("make release", self.messages)
        self.assertIn("make migrate", self.messages)

    def test_missing_script_path_is_flagged(self):
        self.assertIn("./scripts/deploy.sh", self.messages)

    def test_known_commands_are_not_flagged(self):
        self.assertNotIn("npm run test", self.messages)
        self.assertNotIn("make build", self.messages)

    def test_exit_code_is_one(self):
        self.assertEqual(run_cli(str(FIXTURES / "stale")).returncode, 1)


class MissingBasicsTest(unittest.TestCase):
    def setUp(self):
        self.report = lint.lint(FIXTURES / "no_basics")
        self.found = codes(self.report)

    def test_missing_test_command(self):
        self.assertIn("missing_test_command", self.found)

    def test_missing_build_command(self):
        self.assertIn("missing_build_command", self.found)

    def test_missing_layout_section(self):
        self.assertIn("missing_layout_section", self.found)


class BloatTest(unittest.TestCase):
    def setUp(self):
        self.report = lint.lint(FIXTURES / "bloat")
        self.found = codes(self.report)

    def test_long_file_is_flagged(self):
        self.assertIn("too_long", self.found)

    def test_duplicate_heading_is_flagged(self):
        self.assertIn("duplicate_heading", self.found)

    def test_custom_line_budget(self):
        report = lint.lint(FIXTURES / "bloat", max_lines=500)
        self.assertNotIn("too_long", codes(report))


class MissingFileTest(unittest.TestCase):
    def test_missing_claude_md_is_an_error(self):
        report = lint.lint(FIXTURES / "empty")
        self.assertIn("missing_claude_md", codes(report))
        self.assertEqual(run_cli(str(FIXTURES / "empty")).returncode, 1)

    def test_non_directory_exits_two(self):
        self.assertEqual(run_cli(str(FIXTURES / "empty" / "README.md")).returncode, 2)


class JsonOutputTest(unittest.TestCase):
    def test_json_flag_prints_documented_schema(self):
        result = run_cli(str(FIXTURES / "stale"), "--json")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(
            set(payload),
            {"version", "path", "file", "max_lines", "summary", "findings"},
        )
        self.assertEqual(set(payload["summary"]), {"errors", "warnings", "findings"})
        for finding in payload["findings"]:
            self.assertEqual(set(finding), {"level", "code", "line", "message"})
            self.assertIn(finding["level"], {"error", "warning"})
            self.assertIsInstance(finding["line"], int)

    def test_json_summary_matches_findings(self):
        payload = json.loads(run_cli(str(FIXTURES / "stale"), "--json").stdout)
        self.assertEqual(payload["summary"]["findings"], len(payload["findings"]))
        self.assertEqual(
            payload["summary"]["errors"],
            sum(1 for f in payload["findings"] if f["level"] == "error"),
        )


class ProseTest(unittest.TestCase):
    def test_prose_that_looks_like_commands_is_ignored(self):
        report = lint.lint(FIXTURES / "clean")
        self.assertEqual(report["findings"], [])


if __name__ == "__main__":
    unittest.main()
