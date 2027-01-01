import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
from claude_md_lint import lint_claude_md


class TestClaudeMdLint(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.test_dir)

    def test_valid_claude_md(self):
        # Create valid CLAUDE.md, package.json, and script
        claude_content = (
            "# Project\n\n"
            "## Build & Run\nRun build with `npm run build`.\n\n"
            "## Testing\nRun tests with `npm test`.\n\n"
            "## Project Layout\n- `src/`\n- `./scripts/setup.sh`\n"
        )
        with open(os.path.join(self.test_dir, "CLAUDE.md"), "w") as f:
            f.write(claude_content)

        pkg_content = json.dumps({"scripts": {"build": "webpack", "test": "jest"}})
        with open(os.path.join(self.test_dir, "package.json"), "w") as f:
            f.write(pkg_content)

        os.makedirs(os.path.join(self.test_dir, "scripts"), exist_ok=True)
        with open(os.path.join(self.test_dir, "scripts", "setup.sh"), "w") as f:
            f.write("echo setup")

        result = lint_claude_md(self.test_dir)
        self.assertTrue(result["exists"])
        self.assertEqual(result["summary"]["errors"], 0)
        self.assertTrue(result["summary"]["passed"])

    def test_missing_file(self):
        result = lint_claude_md(self.test_dir)
        self.assertFalse(result["exists"])
        self.assertEqual(result["summary"]["errors"], 1)
        self.assertFalse(result["summary"]["passed"])
        self.assertEqual(result["findings"][0]["check"], "missing_file")

    def test_missing_basics(self):
        # CLAUDE.md without test or build mentions
        claude_content = "# Project\nSome text without commands or layout.\n"
        with open(os.path.join(self.test_dir, "CLAUDE.md"), "w") as f:
            f.write(claude_content)

        result = lint_claude_md(self.test_dir)
        self.assertTrue(result["exists"])
        self.assertFalse(result["summary"]["passed"])
        checks = [f["check"] for f in result["findings"]]
        self.assertIn("missing_basics", checks)

    def test_stale_commands(self):
        # CLAUDE.md referencing non-existent npm script and non-existent script path
        claude_content = (
            "# Project\n"
            "## Testing\nRun `npm test`.\n"
            "## Build\nRun `npm run non-existent-script`.\n"
            "## Script\nRun `./scripts/missing.sh`.\n"
            "## Project Layout\nLayout structure here.\n"
        )
        with open(os.path.join(self.test_dir, "CLAUDE.md"), "w") as f:
            f.write(claude_content)

        pkg_content = json.dumps({"scripts": {"test": "pytest"}})
        with open(os.path.join(self.test_dir, "package.json"), "w") as f:
            f.write(pkg_content)

        result = lint_claude_md(self.test_dir)
        self.assertTrue(result["exists"])
        self.assertFalse(result["summary"]["passed"])
        
        stale_findings = [f for f in result["findings"] if f["check"] == "stale_command"]
        self.assertGreaterEqual(len(stale_findings), 2)

    def test_bloat_headings_and_lines(self):
        # CLAUDE.md with duplicated headings and > 200 lines
        lines = ["# Introduction", "## Build & Run", "Run tests with pytest."]
        for i in range(210):
            lines.append(f"Line {i}")
        lines.append("# Introduction") # Duplicate heading

        with open(os.path.join(self.test_dir, "CLAUDE.md"), "w") as f:
            f.write("\n".join(lines))

        result = lint_claude_md(self.test_dir)
        self.assertTrue(result["exists"])
        bloat_findings = [f for f in result["findings"] if f["check"] == "bloat"]
        self.assertGreaterEqual(len(bloat_findings), 2)


if __name__ == "__main__":
    unittest.main()
