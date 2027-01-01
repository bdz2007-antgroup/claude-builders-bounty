# claude-md-lint

A small, dependency-free linter for `CLAUDE.md`: it catches commands that no longer
exist, essentials that went missing, and a file that has grown into noise.

Python 3.8+, standard library only. No install step.

## Usage

```bash
python3 claude_md_lint.py <repo-path>          # human-readable report
python3 claude_md_lint.py <repo-path> --json   # machine-readable report
python3 claude_md_lint.py <repo-path> --max-lines 300
```

| Exit code | Meaning |
| --- | --- |
| `0` | No error-level findings (warnings may exist). |
| `1` | At least one error-level finding. |
| `2` | Usage problem: the path is not a directory. |

## Example

Given a `CLAUDE.md` that says:

```markdown
# Demo Service

## Project layout

- `src/` application code
- `scripts/` helpers

## Commands

- Install: `npm install`
- Test: `npm test`
- Lint: `npm run lint`
- Release: `make release`
- Deploy: `./scripts/deploy.sh production`
```

where `package.json` defines `test` but not `lint`, the `Makefile` has no `release`
target, and `scripts/deploy.sh` was deleted:

```console
$ python3 claude_md_lint.py .
CLAUDE.md:12: error: `npm run lint` is not a script in package.json [stale_command]
CLAUDE.md:13: error: `make release` is not a target in the Makefile [stale_command]
CLAUDE.md:14: error: `./scripts/deploy.sh` does not exist in the repo [stale_command]
3 error(s), 0 warning(s) in .
$ echo $?
1
```

`--json` prints the same findings as structured data:

```json
{
  "version": "1.0.0",
  "path": ".",
  "file": "CLAUDE.md",
  "max_lines": 200,
  "summary": { "errors": 3, "warnings": 0, "findings": 3 },
  "findings": [
    {
      "level": "error",
      "code": "stale_command",
      "line": 12,
      "message": "`npm run lint` is not a script in package.json"
    }
  ]
}
```

### JSON schema

| Field | Type | Notes |
| --- | --- | --- |
| `version` | string | Linter version. |
| `path` | string | The repo path that was linted. |
| `file` | string \| null | The file that was found, `null` when missing. |
| `max_lines` | number | Line budget in effect for this run. |
| `summary` | object | `errors`, `warnings`, `findings` counts. |
| `findings` | array | Sorted by line, then code. |
| `findings[].level` | `"error"` \| `"warning"` | Drives the exit code. |
| `findings[].code` | string | Stable identifier, see the table below. |
| `findings[].line` | number | 1-based line, `0` for whole-file findings. |
| `findings[].message` | string | One sentence, includes the offending token. |

## Checks

| Code | Level | Fires when |
| --- | --- | --- |
| `stale_command` | error | `npm run <x>`, `yarn/pnpm/bun <x>`, `make <x>`, or a `scripts/`, `bin/`, `tools/` path is referenced but not defined or not present. |
| `missing_test_command` | error | No recognised test command in the file. |
| `missing_build_command` | error | No recognised build or run command in the file. |
| `missing_layout_section` | warning | No heading about project layout, structure, architecture, or directory tree. |
| `too_long` | warning | File is longer than `--max-lines` (default 200). |
| `duplicate_heading` | warning | A heading repeats an earlier one. |
| `missing_claude_md` | error | No `CLAUDE.md` (or `claude.md`) at the repo root. |

Commands are collected from inline code spans, fenced code blocks, and `$ `-prefixed
lines only, so ordinary prose ("make sure the tests pass") never produces a finding.

## Design notes

- **Static and read-only.** It never executes anything from the repo under test, never
  writes files, and needs no network. Running a stranger's CLAUDE.md commands would be
  an arbitrary-code-execution surface, so the linter only reads text.
- **Conservative.** A finding means "this instruction cannot work as written". When the
  linter cannot decide (a Makefile it cannot parse, a script path with a glob), it stays
  quiet rather than guessing.
- **Stable codes and schema.** `code` values and the JSON shape are part of the
  interface, so the output can be wired into CI or an agent loop.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

18 cases: a clean repo, stale commands, missing basics, bloat and duplicate headings, a
missing `CLAUDE.md`, prose that only looks like commands, plus CLI-level checks for exit
codes and the JSON schema. Each case builds its repo in a temporary directory, so the
suite has no fixture tree to drift.

## Limitations

- Root-level `package.json` and `Makefile` only; run once per package in a monorepo.
- Recognises a fixed list of common test/build commands; unusual toolchains are not
  detected as "missing".
- Line budget counts all lines, including code blocks.
