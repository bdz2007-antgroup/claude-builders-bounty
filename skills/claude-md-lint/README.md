# claude-md-lint

Use Python 3.10+ from this directory. No packages or network required.

```sh
python3 claude_md_lint.py /path/to/repo
python3 claude_md_lint.py . --json
python3 -m unittest -v
```

The first two commands check the specified root. The last runs the CLI against temporary fixtures.
For example, a CLAUDE.md containing only `npm run gone` in a project without that script prints:

```text
error stale-npm L1: Not found: npm run gone
error missing-test L0: Missing test command
error missing-run L0: Missing build/run command
error missing-layout L0: Missing project layout heading
4 errors, 0 warnings
```

JSON output is an object with integer `errors` and array `findings`. Each finding has
a string `code`, `level` ("error" or "warning"), integer `line` (1-based, 0 for file-wide
findings), and a human-readable string `message`. A clean report is
`{"errors": 0, "findings": []}`. Exit 1 means errors, 0 means clean or warnings only.

## Scope

Checks literal npm run names in root package.json scripts, simple explicit Makefile targets
and regular ./scripts/ files under the root. Commands are never executed.
Use an ATX heading such as ## Project layout or ## Repository structure.
Commands inside fenced examples count, headings inside fences do not.
Test and run detection uses common tool names and command words such as test, build,
dev and start. Missing essentials and stale commands are errors. Repeated headings
(case and whitespace normalized) and files over 200 lines are warnings.

This is a static heuristic. Prose may match commands. It does not evaluate shell variables,
quoted filenames with spaces, nested working directories, Make includes or computed targets.
Only the first target per make invocation is checked. Top-level input files must be
regular UTF-8 files, not symlinks.
