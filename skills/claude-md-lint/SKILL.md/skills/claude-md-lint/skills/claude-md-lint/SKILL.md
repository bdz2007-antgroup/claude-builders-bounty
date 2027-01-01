---
name: claude-md-lint
description: Lint a project's CLAUDE.md for stale commands, missing essentials and bloat. Use when a CLAUDE.md may reference scripts that no longer exist, or before relying on a repo's CLAUDE.md instructions.
---

# claude-md-lint

`CLAUDE.md` drifts. Commands point at scripts that were renamed or deleted, the test
instruction disappears, and the file grows into duplicated noise. This skill checks a
repo's `CLAUDE.md` in about a second, with no dependencies beyond Python 3.8+.

## Run it

```bash
python3 claude_md_lint.py /path/to/repo
```

Exit code is `1` when there are error-level findings, `0` when there are none, and `2`
for a usage problem (path is not a directory).

## What it checks

| Code | Level | Meaning |
| --- | --- | --- |
| `stale_command` | error | A `npm run <x>` / `yarn <x>` / `make <x>` / `./scripts/...` command in the file is not defined in `package.json`, the `Makefile`, or on disk. |
| `missing_test_command` | error | No test command anywhere in the file. |
| `missing_build_command` | error | No build or run command anywhere in the file. |
| `missing_layout_section` | warning | No project-layout / structure / architecture heading. |
| `too_long` | warning | The file is over the line budget (`--max-lines`, default 200). |
| `duplicate_heading` | warning | The same heading appears twice. |
| `missing_claude_md` | error | There is no `CLAUDE.md` at the repo root. |

Commands are only read from code contexts: inline code spans, fenced blocks, and lines
starting with `$ `. Prose like "make sure to run the tests" is ignored, so the linter
does not invent findings from normal writing.

## Use it in a loop

```bash
python3 claude_md_lint.py . --json | jq -r '.findings[] | "\(.line)\t\(.code)\t\(.message)"'
```

Fix the error-level rows first: they are the instructions Claude Code will follow and
silently fail on. Warnings are hygiene, and the line budget is yours to set.

## Limits

- Reads `package.json` and `Makefile` at the repo root only, so a monorepo with nested
  packages needs one run per package directory.
- Only recognises commands written in backticks, fenced blocks, or after `$ `.
- A command that exists but is broken (a script that exits non-zero) is out of scope;
  this is a static check.
