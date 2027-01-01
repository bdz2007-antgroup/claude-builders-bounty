# claude-md-lint

Run from this directory using Python 3.8+ (standard library only).

```sh
python3 claude_md_lint.py /path/to/repo
python3 claude_md_lint.py /path/to/repo --json
python3 -m unittest -v
```

The argument is a directory containing a root-level `CLAUDE.md`. No command in
the repository is executed. No files are written. Tests build disposable
repositories in the OS temporary directory.

## Example

Given this `CLAUDE.md` and a package with no `ship` script:

```md
# Project layout
Source lives in src/.
Run pytest and cargo build.
Publish with npm run ship.
```

The text report is:

```text
CLAUDE.md:4: error [stale-npm] Unknown command: npm run ship
1 error(s), 0 warning(s)
```

Adding a `ship` entry under `scripts` in `package.json` or removing the stale
instruction gives this report with `--json`:

```json
{"file":"CLAUDE.md","errors":0,"warnings":0,"findings":[]}
```

## Report format

The root object contains `file` (string), `errors` and `warnings` (integer
counts), and `findings` (array). Each finding has:

| Key | Meaning |
| --- | --- |
| code | Stable check ID listed below |
| level | `error` or `warning` |
| line | One-based line number or null for file-wide issues |
| message | Human-readable explanation |

Exit status is 1 for any error, 0 for clean or warning-only reports, and 2
for invalid CLI usage.

## Checks and scope

- `stale-npm`, `stale-make`, `stale-path` check literal `npm run NAME`,
  `make TARGET`, and `./scripts/FILE` references against root package scripts,
  explicit Makefile targets, and regular files inside the scripts directory.
  An absent manifest supplies no definitions. Malformed JSON or an unreadable
  manifest gives `invalid-manifest`. An absent or unreadable instruction file
  gives `missing-file` or `unreadable`.
- `missing-test`, `missing-build`, `missing-layout` require a test command,
  a build or run command, and a layout heading. Examples include `pytest`,
  `python -m unittest`, `npm test`, `make build`, `npm run dev`, `cargo run`
  and `## Project structure`. Stale targets do not satisfy these requirements.
- `duplicate-heading` and `long-file` are warnings. ATX headings outside
  fenced code are compared without case or whitespace differences. More
  than 200 lines triggers the size warning.

Checks are static heuristics for common Markdown and literal shell snippets.
Generated or included Make targets, shell variables, paths with spaces, and
workspace-specific package selection require human review. Files use UTF-8.
