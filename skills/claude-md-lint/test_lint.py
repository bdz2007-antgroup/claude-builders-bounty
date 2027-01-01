import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).with_name("claude_md_lint.py").resolve()
GOOD = "# Project Layout\n`npm run test`\n`make build`\n./scripts/bootstrap.sh\n"


class LinterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.write("package.json", '{"scripts":{"test":"exit 99"}}')
        self.write("Makefile", "build release: input\n\texit 99\n")
        self.write("scripts/bootstrap.sh", "exit 99")

    def write(self, path, data):
        file = self.root / path
        file.parent.mkdir(exist_ok=True)
        file.write_text(data, encoding="utf-8")

    def check(self, doc, status, codes):
        if doc is not None:
            self.write("CLAUDE.md", doc)
        result = subprocess.run([sys.executable, str(CLI), "--json", str(self.root)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, status, result.stderr + result.stdout)
        data = json.loads(result.stdout)
        self.assertEqual([f["code"] for f in data["findings"]], codes)
        self.assertEqual(bool(data["errors"]), bool(status))
        return data["findings"]

    def test_existing(self):
        self.check(GOOD + "make release", 0, [])

    def test_prose_and_module(self):
        self.check("# Layout\nMake sure to make a backup.\npython -m unittest", 1,
                   ["missing-run"])

    def test_stale(self):
        items = self.check(GOOD + "npm run absent\nmake old\n./scripts/gone.sh", 1,
                           ["stale-npm", "stale-make", "stale-script"])
        self.assertEqual([f["line"] for f in items], [5, 6, 7])

    def test_empty(self):
        self.check("", 1, ["missing-test", "missing-run", "missing-layout"])

    def test_missing_document(self):
        self.check(None, 1, ["missing-file"])

    def test_warnings(self):
        exact = GOOD + "\n" * 196
        self.check(exact, 0, [])
        self.check(exact + "## PROJECT layout", 0, ["duplicate-heading", "long-file"])

    def test_fenced_commands_not_headings(self):
        self.check("~~~sh\n# Layout\npytest\npython app.py\n~~~", 1, ["missing-layout"])

    def test_invalid_json(self):
        self.write("package.json", "{")
        self.check(GOOD, 1, ["invalid-package", "stale-npm", "missing-test"])

    def test_no_outside_references(self):
        self.check(GOOD + "./scripts/../Makefile", 1, ["stale-script"])


if __name__ == "__main__":
    unittest.main()
