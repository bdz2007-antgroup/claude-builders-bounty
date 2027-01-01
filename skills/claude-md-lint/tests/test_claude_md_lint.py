"""Tests for claude-md-lint.

Run with: python3 -m unittest discover -s tests -v

Each test builds the repo it needs in a temporary directory, so the suite carries no
fixture tree of its own and cannot drift from the linter.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "claude_md_lint.py"

sys.path.insert(0, str(ROOT))
import claude_md_lint as lint  # noqa: E402

CLEAN_MD = """# Demo Service

## Project layout

- `src/` application code
- `scripts/deploy.sh` deploy helper

## Commands

- Install: `npm install`
- Test: `npm test`
- Lint: `npm run lint`
- Build and run locally: `npm run dev`
- Full check: `make check`
- Deploy: `./scripts/deploy.sh staging`
"""

CLEAN_PACKAGE = json.dumps(
    {
        "name": "demo-service",
        "scripts": {
            "test": "pytest -q",
            "lint": "ruff check .",
            "dev": "uvicorn app:main --reload",
            "build": "python -m build",
        },
    }
)

CLEAN_MAKEFILE = ".PHONY: check build\n\ncheck:\n\tpython -m pytest -q\n\nbuild:\n\tpython -m build\n"

STALE_MD = """# Legacy Tool

## Project layout

- `src/` code

## Commands

- Test: `npm test`
- Lint: `npm run lint`
- Release: `make release`
- Deploy: `./scripts/deploy.sh production`
- Migrate: `make migrate`
"""

STALE_PACKAGE = json.dumps({"name": "legacy-tool", "scripts": {"test": "node test.js", "build": "node build.js"}})

STALE_MAKEFILE = ".PHONY: build\n\nbuild:\n\tnode build.js\n"

NO_BASICS_MD = """# Notes

Some guidance for the agent.

Be careful and read the code first.
"""


class RepoCase(unittest.TestCase):
    """Base class that builds a throwaway repo per test."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def write(self, relative: str, text: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def codes(self, **kwargs) -> list[str]:
        return [item["code"] for item in lint.lint(self.root, **kwargs)["findings"]]

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.root), *args],
            capture_output=True,
            text=True,
        )


class CleanRepoTest(RepoCase):
    def setUp(self):
        super().setUp()
        self.write("CLAUDE.md", CLEAN_MD)
        self.write("package.json", CLEAN_PACKAGE)
        self.write("Makefile", CLEAN_MAKEFILE)
        self.write("scripts/deploy.sh", "#!/bin/sh\necho deploy \"$1\"\n")

    def test_clean_repo_has_no_findings(self):
        self.assertEqual(self.codes(), [])

    def test_clean_repo_exits_zero(self):
        self.assertEqual(self.cli().returncode, 0)


class StaleCommandTest(RepoCase):
    def setUp(self):
        super().setUp()
        self.write("CLAUDE.md", STALE_MD)
        self.write("package.json", STALE_PACKAGE)
        self.write("Makefile", STALE_MAKEFILE)
        report = lint.lint(self.root)
        self.messages = " | ".join(f["message"] for f in report["findings"] if f["code"] == "stale_command")

    def test_unknown_npm_script_is_flagged(self):
        self.assertIn("npm run lint", self.messages)

    def test_unknown_make_targets_are_flagged(self):
        self.assertIn("make release", self.messages)
        self.assertIn("make migrate", self.messages)

    def test_missing_script_path_is_flagged(self):
        self.assertIn("./scripts/deploy.sh", self.messages)

    def test_known_commands_are_not_flagged(self):
        self.assertNotIn("npm run test", self.messages)
        self.assertNotIn("make build", self.messages)

    def test_stale_repo_exits_one(self):
        self.assertEqual(self.cli().returncode, 1)


class MissingBasicsTest(RepoCase):
    def setUp(self):
        super().setUp()
        self.write("CLAUDE.md", NO_BASICS_MD)

    def test_missing_test_command(self):
        self.assertIn("missing_test_command", self.codes())

    def test_missing_build_command(self):
        self.assertIn("missing_build_command", self.codes())

    def test_missing_layout_section(self):
        self.assertIn("missing_layout_section", self.codes())


class BloatTest(RepoCase):
    def setUp(self):
        super().setUp()
        lines = ["# Big", "", "## Project layout", "", "- `src/`", "", "## Commands", "", "- Test: `pytest -q`", "- Build: `make build`"]
        lines += [f"- filler {i}" for i in range(95)]
        lines += ["", "## Setup", "", "- one", "", "## Setup", "", "- two", ""]
        lines += [f"- more filler {i}" for i in range(95)]
        self.write("CLAUDE.md", "\n".join(lines) + "\n")

    def test_long_file_is_flagged(self):
        self.assertIn("too_long", self.codes())

    def test_duplicate_heading_is_flagged(self):
        self.assertIn("duplicate_heading", self.codes())

    def test_line_budget_is_configurable(self):
        self.assertNotIn("too_long", self.codes(max_lines=500))


class MissingFileTest(RepoCase):
    def test_missing_claude_md_is_an_error(self):
        self.write("README.md", "no CLAUDE.md here\n")
        self.assertIn("missing_claude_md", self.codes())
        self.assertEqual(self.cli().returncode, 1)

    def test_non_directory_exits_two(self):
        self.write("README.md", "x\n")
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.root / "README.md")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)


class JsonOutputTest(RepoCase):
    def setUp(self):
        super().setUp()
        self.write("CLAUDE.md", STALE_MD)
        self.write("package.json", STALE_PACKAGE)
        self.write("Makefile", STALE_MAKEFILE)

    def test_json_flag_prints_documented_schema(self):
        result = self.cli("--json")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(set(payload), {"version", "path", "file", "max_lines", "summary", "findings"})
        self.assertEqual(set(payload["summary"]), {"errors", "warnings", "findings"})
        for finding in payload["findings"]:
            self.assertEqual(set(finding), {"level", "code", "line", "message"})
            self.assertIn(finding["level"], {"error", "warning"})
            self.assertIsInstance(finding["line"], int)

    def test_json_summary_matches_findings(self):
        payload = json.loads(self.cli("--json").stdout)
        self.assertEqual(payload["summary"]["findings"], len(payload["findings"]))
        self.assertEqual(
            payload["summary"]["errors"],
            sum(1 for f in payload["findings"] if f["level"] == "error"),
        )


class ProseTest(RepoCase):
    def test_prose_that_looks_like_commands_is_ignored(self):
        self.write("CLAUDE.md", CLEAN_MD + "\nPlease make sure to run npm run nothing and make tea.\n")
        self.write("package.json", CLEAN_PACKAGE)
        self.write("Makefile", CLEAN_MAKEFILE)
        self.write("scripts/deploy.sh", "#!/bin/sh\n")
        self.assertEqual(self.codes(), [])


if __name__ == "__main__":
    unittest.main()
