# claude-md-lint

Lint a project's `CLAUDE.md` for stale commands and missing essentials
before trusting or editing it.

## When to use

- Starting work in a repo whose `CLAUDE.md` may have drifted
- After renaming npm scripts, Make targets, or `scripts/` files
- In CI, to keep `CLAUDE.md` honest as the project changes

## Usage

```bash
python3 claude_md_lint.py <repo-path>          # human-readable report
python3 claude_md_lint.py <repo-path> --json   # machine-readable
python3 claude_md_lint.py <repo-path> --strict # warnings fail too
```

Read-only, Python 3.9+ standard library only, executes nothing from the
repo. Exit code 1 means error-level findings; 0 means clean (warnings
allowed unless `--strict`); 2 means the path was wrong.

## What it checks

- **Stale commands** — `npm run <x>` / yarn / pnpm / bun and
  `npm test`-style shorthands against `package.json` (including
  `cd web && …` and `--prefix`), `make <x>` against Makefile targets
  (including `-C`, `.PHONY`, and `include`d files), and
  `./scripts/...` paths against the disk.
- **Missing basics** — no test command, no build/run command, or no
  project-layout section.
- **Bloat** — over 200 lines (`--max-lines` to change) or duplicated
  headings.

Findings carry line numbers, e.g.
`CLAUDE.md:6: error [stale-npm-script] ...`. Fix the reference or the
underlying script, then re-run until it exits 0. Full check list, JSON
schema, and examples: see `README.md` in this directory.
