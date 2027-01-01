# claude-md-lint

A small, read-only linter for a project's `CLAUDE.md`. It catches the
drift that makes Claude Code follow instructions that are no longer true:
commands pointing at scripts that were renamed or deleted, missing
test/build/layout essentials, and files that have bloated past usefulness.

Python 3.9+, standard library only. It parses `CLAUDE.md`,
`package.json`, and Makefiles as text and **never executes anything**
from the repository it checks.

## Usage

```bash
python3 claude_md_lint.py <repo-path>
python3 claude_md_lint.py <repo-path> --json
python3 claude_md_lint.py <repo-path> --strict --max-lines 150
```

`<repo-path>` is the repo root; the linter reads `CLAUDE.md` there, or
`.claude/CLAUDE.md` if that is where it lives. Pointing it directly at a
`CLAUDE.md` file also works. Exit codes: `0` no errors, `1` error-level
findings (warnings too, under `--strict`), `2` usage error.

### Example

Given a `CLAUDE.md` that references a renamed npm script, a deleted Make
target, and a missing deploy script, with no test command and no layout
section:

```text
$ python3 claude_md_lint.py .
CLAUDE.md:6: error [stale-npm-script] `npm run ship` is not defined in package.json (scripts: build)
CLAUDE.md:7: error [stale-make-target] `make zip` is not a target in ./Makefile
CLAUDE.md:8: error [stale-script-path] `./scripts/deploy.sh` is referenced but does not exist
CLAUDE.md: error [missing-build-or-run-command] no build or run command found (e.g. `npm run build`, `make build`, `python3 main.py`)
CLAUDE.md: error [missing-project-layout] no project-layout section found (add a heading such as '## Project layout' describing the main directories)
CLAUDE.md: error [missing-test-command] no test command found (e.g. `npm test`, `pytest`, `make test`)
6 error(s), 0 warning(s)
```

A clean file prints just `0 error(s), 0 warning(s)` and exits 0.

## Checks

Errors (exit 1):

| Code | Meaning |
|---|---|
| `missing-claude-md` | No `CLAUDE.md` or `.claude/CLAUDE.md` in the repo root |
| `stale-npm-script` | `npm run <x>` (also yarn/pnpm/bun, and the `npm test` / `npm start` shorthands) where `<x>` is not in `package.json` scripts. `cd web && npm run build` and `npm --prefix web run build` are checked against `web/package.json` |
| `stale-make-target` | `make <x>` where `<x>` is not a target in the Makefile (`.PHONY` names, multi-target rules, and `include`d files count; `make -C web lint` checks `web/Makefile`) |
| `stale-script-path` | `./scripts/...` referenced but not on disk; also `bash scripts/...`, `python3 tools/...` style references |
| `missing-test-command` | No recognisable test command (`npm test`, `pytest`, `go test`, `make test`, …) |
| `missing-build-or-run-command` | No recognisable build/run command (`npm run build`, `make build`, `cargo run`, `python3 main.py`, …) |
| `missing-project-layout` | No layout/structure/architecture heading and no directory tree |

Warnings (exit 0 unless `--strict`):

| Code | Meaning |
|---|---|
| `file-too-long` | More than `--max-lines` lines (default 200) |
| `duplicate-heading` | Same heading level and text repeated |
| `script-not-executable` | A directly invoked `./scripts/...` file lacks the executable bit |
| `invalid-package-json` | `package.json` is not valid JSON, so its scripts could not be verified (they are not reported as stale) |

Deliberate non-goals, to keep false positives down: placeholders such as
`npm run <script>` are ignored; `make` in prose ("make sure …") is not
treated as a Make invocation (Make references are only read from fenced
blocks, inline code, and command-like lines); headings inside fenced
blocks do not count as headings; dynamic Makefile targets (pattern rules,
variable includes) and shell expansions are not resolved.

## JSON output

`--json` prints one object:

```json
{
  "repo": "/path/to/repo",
  "file": "CLAUDE.md",
  "ok": false,
  "summary": {"errors": 1, "warnings": 0, "total": 1},
  "findings": [
    {
      "severity": "error",
      "code": "stale-npm-script",
      "message": "`npm run ship` is not defined in package.json (scripts: build)",
      "line": 6
    }
  ]
}
```

Schema: `repo` is the absolute repo path; `file` is the `CLAUDE.md`
path relative to the repo (`"CLAUDE.md"` or `".claude/CLAUDE.md"`), or
`null` when none was found; `ok` is true when there are no errors;
`summary` counts findings by severity; each finding has `severity`
(`"error"` or `"warning"`), a stable `code` from the tables above, a
human-readable `message`, and `line` — the 1-based line in `CLAUDE.md`,
or `null` for file-level findings. Findings are sorted by line, with
file-level findings last, so output is deterministic and diff-friendly
in CI.

## Tests

```bash
python3 -m unittest discover -s tests -v
# or: pytest tests/
```

Static fixtures live in `tests/fixtures/` (`clean/` and `stale/` repos);
the rest build disposable repos in a temp directory.
