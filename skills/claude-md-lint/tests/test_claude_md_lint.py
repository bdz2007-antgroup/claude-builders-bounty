"""Tests for claude_md_lint. Run from the skill directory:

    python3 -m unittest discover -s tests -v
    # or: pytest tests/
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(SKILL_DIR))

import claude_md_lint as lint_mod  # noqa: E402

CLEAN_CLAUDE = """# Demo

## Project layout

- `src/` application code

## Commands

```bash
npm run build
npm test
make lint
./scripts/run.sh
```
"""


def make_repo(root: Path, files: dict) -> Path:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


def codes(report) -> set:
    return {f.code for f in report.findings}


def run_cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SKILL_DIR / "claude_md_lint.py"), *args],
        capture_output=True, text=True, timeout=30,
    )


class FixtureTests(unittest.TestCase):
    def test_clean_fixture_has_no_errors(self):
        report = lint_mod.lint(FIXTURES / "clean")
        self.assertEqual(report.errors, 0, report.to_dict())
        self.assertTrue(report.ok)

    def test_clean_fixture_cli_exit_zero(self):
        result = run_cli(str(FIXTURES / "clean"))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("0 error(s)", result.stdout)

    def test_stale_fixture_flags_all_three_command_kinds(self):
        report = lint_mod.lint(FIXTURES / "stale")
        self.assertTrue(
            {"stale-npm-script", "stale-make-target", "stale-script-path"}
            <= codes(report),
            report.to_dict(),
        )
        lines = {f.code: f.line for f in report.findings}
        self.assertEqual(lines["stale-npm-script"], 6)
        self.assertEqual(lines["stale-make-target"], 7)
        self.assertEqual(lines["stale-script-path"], 8)

    def test_stale_fixture_cli_exit_one(self):
        result = run_cli(str(FIXTURES / "stale"))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)


class TempRepoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def clean_repo(self, claude=CLEAN_CLAUDE, extra=None):
        files = {
            "CLAUDE.md": claude,
            "package.json": json.dumps(
                {"scripts": {"build": "tsc", "test": "vitest"}}
            ),
            "Makefile": ".PHONY: lint\n\nlint:\n\tnpx eslint .\n",
            "scripts/run.sh": "#!/bin/sh\necho ok\n",
        }
        files.update(extra or {})
        make_repo(self.root, files)
        (self.root / "scripts/run.sh").chmod(0o755)
        return self.root

    def test_missing_basics(self):
        make_repo(self.root, {"CLAUDE.md": "# Demo\n\nBe nice.\n"})
        report = lint_mod.lint(self.root)
        self.assertEqual(
            codes(report),
            {"missing-test-command", "missing-build-or-run-command",
             "missing-project-layout"},
        )
        self.assertEqual(report.errors, 3)

    def test_missing_claude_md(self):
        report = lint_mod.lint(self.root)
        self.assertIn("missing-claude-md", codes(report))
        self.assertIsNone(report.file)
        result = run_cli("--json", str(self.root))
        self.assertEqual(result.returncode, 1)
        self.assertIsNone(json.loads(result.stdout)["file"])

    def test_dot_claude_fallback(self):
        self.clean_repo()
        (self.root / ".claude").mkdir()
        (self.root / "CLAUDE.md").rename(self.root / ".claude/CLAUDE.md")
        report = lint_mod.lint(self.root)
        self.assertEqual(report.file, ".claude/CLAUDE.md")
        self.assertEqual(report.errors, 0, report.to_dict())

    def test_bloat_and_duplicate_headings_are_warnings(self):
        body = "# Demo\n\n## Notes\n\n## Notes\n" + "filler\n" * 210
        claude = body + "\n## Project layout\n\n`npm test`, `npm run build`\n"
        self.clean_repo(claude=claude)
        report = lint_mod.lint(self.root)
        self.assertIn("file-too-long", codes(report))
        self.assertIn("duplicate-heading", codes(report))
        self.assertEqual(report.errors, 0, report.to_dict())
        self.assertEqual(run_cli(str(self.root)).returncode, 0)
        self.assertEqual(run_cli("--strict", str(self.root)).returncode, 1)

    def test_exactly_200_lines_is_not_bloat(self):
        lines = CLEAN_CLAUDE.splitlines()
        claude = "\n".join(lines + [""] * (200 - len(lines))) + "\n"
        self.clean_repo(claude=claude)
        self.assertNotIn("file-too-long", codes(lint_mod.lint(self.root)))

    def test_max_lines_flag(self):
        self.clean_repo()
        result = run_cli("--max-lines", "5", str(self.root))
        self.assertIn("file-too-long", result.stdout)
        self.assertEqual(result.returncode, 0)  # warning only

    def test_json_schema(self):
        make_repo(self.root, {
            "CLAUDE.md": "# Demo\n\n```bash\nnpm run ship\n```\n",
            "package.json": '{"scripts": {"build": "tsc"}}',
        })
        result = run_cli("--json", str(self.root))
        self.assertEqual(result.returncode, 1)
        data = json.loads(result.stdout)
        self.assertEqual(
            set(data), {"repo", "file", "ok", "summary", "findings"}
        )
        self.assertFalse(data["ok"])
        self.assertEqual(data["file"], "CLAUDE.md")
        self.assertEqual(
            data["summary"]["total"],
            data["summary"]["errors"] + data["summary"]["warnings"],
        )
        stale = [f for f in data["findings"]
                 if f["code"] == "stale-npm-script"]
        self.assertEqual(len(stale), 1)
        self.assertEqual(
            stale[0],
            {"severity": "error", "code": "stale-npm-script",
             "message": stale[0]["message"], "line": 4},
        )
        self.assertIn("ship", stale[0]["message"])

    def test_nested_cd_and_make_dash_c(self):
        claude = CLEAN_CLAUDE + """
```bash
cd web && npm run build
make -C web lint
cd web && npm run deploy
```
"""
        self.clean_repo(claude=claude, extra={
            "web/package.json": '{"scripts": {"build": "vite build"}}',
            "web/Makefile": "lint:\n\tnpx eslint .\n",
        })
        report = lint_mod.lint(self.root)
        stale = [f for f in report.findings
                 if f.code == "stale-npm-script"]
        self.assertEqual(len(stale), 1, report.to_dict())
        self.assertIn("deploy", stale[0].message)
        self.assertNotIn("stale-make-target", codes(report))

    def test_placeholders_and_prose_make_are_not_flagged(self):
        claude = CLEAN_CLAUDE + """
Use `npm run <script>` and `make <target>` as templates.
make sure the tests pass before pushing.
"""
        self.clean_repo(claude=claude)
        report = lint_mod.lint(self.root)
        self.assertEqual(report.findings, [], report.to_dict())

    def test_malformed_package_json_warns_instead_of_stale(self):
        self.clean_repo(extra={"package.json": "{not json"})
        report = lint_mod.lint(self.root)
        self.assertIn("invalid-package-json", codes(report))
        self.assertNotIn("stale-npm-script", codes(report))
        self.assertEqual(report.errors, 0, report.to_dict())

    def test_npm_test_shorthand_needs_test_script(self):
        self.clean_repo(extra={
            "package.json": '{"scripts": {"build": "tsc"}}',
        })
        report = lint_mod.lint(self.root)
        stale = [f.message for f in report.findings
                 if f.code == "stale-npm-script"]
        self.assertTrue(any("test" in m for m in stale), report.to_dict())

    def test_makefile_phony_include_and_multi_target(self):
        claude = CLEAN_CLAUDE + "\n```bash\nmake fmt check\nmake extra\n```\n"
        self.clean_repo(claude=claude, extra={
            "Makefile": (
                ".PHONY: lint fmt\n\nlint:\n\tnpx eslint .\n\n"
                "fmt check:\n\techo ok\n\ninclude extra.mk\n"
            ),
            "extra.mk": "extra:\n\techo extra\n",
        })
        report = lint_mod.lint(self.root)
        self.assertNotIn("stale-make-target", codes(report),
                         report.to_dict())

    def test_interpreter_script_path(self):
        claude = CLEAN_CLAUDE + "\n```bash\nbash scripts/missing.sh\n```\n"
        self.clean_repo(claude=claude)
        report = lint_mod.lint(self.root)
        self.assertIn("stale-script-path", codes(report))

    def test_headings_inside_fences_ignored(self):
        claude = CLEAN_CLAUDE + "\n```markdown\n## Project layout\n```\n"
        # Layout heading exists for real in CLEAN_CLAUDE; the fenced copy
        # must not count as a duplicate.
        self.clean_repo(claude=claude)
        report = lint_mod.lint(self.root)
        self.assertNotIn("duplicate-heading", codes(report),
                         report.to_dict())

    def test_nonexistent_path_exit_two(self):
        result = run_cli(str(self.root / "nope"))
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
