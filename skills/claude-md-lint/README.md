# claude-md-lint

Check a repository's root `CLAUDE.md` before merging documentation changes. Python 3.8+ and its standard library are sufficient. The linter reads local files only. It never runs npm, Make, or scripts mentioned in the document.

## Run

From the repository containing the skill, check any target checkout, including one whose path contains spaces.

```sh
cd skills/claude-md-lint
python3 claude_md_lint.py "/path/to/target repo"
python3 claude_md_lint.py --json "/path/to/target repo"
python3 -m unittest -v
```

The tests create temporary repositories. They do not require a project checkout or an installed build tool.

## Example

Suppose `package.json` defines only a `build` script, the Makefile has a `test` target, and `scripts/lost.sh` is absent. Use this six-line CLAUDE.md.

```md
# Project layout
- src/
Run `npm run build`, then `make test`.
`npm run lint:ci` and `make docs`
./scripts/lost.sh
## Project Layout
```

The plain report contains four findings and one summary line.

```text
CLAUDE.md:4: error [stale-npm] 'lint:ci' not defined in package.json
CLAUDE.md:4: error [stale-make] 'docs' not defined in Makefile
CLAUDE.md:5: error [missing-script] No file at ./scripts/lost.sh
CLAUDE.md:6: warning [duplicate-heading] Heading 'project layout' repeats line 1
CLAUDE.md: 3 error(s), 1 warning(s)
```

## What is checked

| Severity | Code | Meaning |
| --- | --- | --- |
| error | `missing-file`, `unreadable` | Missing instructions, unreadable UTF-8 input, invalid manifest, or a reference outside the repo |
| error | `stale-npm`, `stale-make`, `missing-script` | No matching npm script, explicit Make target, or file under the referenced path |
| error | `missing-test`, `missing-run`, `missing-layout` | No test command, no build/run command, or no layout heading |
| warning | `duplicate-heading` | Repeated heading after case, whitespace and basic formatting normalization |
| warning | `too-long` | More than 200 lines, including blank and fenced lines |

Commands count in prose, inline code and fences. HTML comments are skipped outside fences. Fenced headings are ignored. Markdown headings can use hashes or an underline. Layout headings include *Project Layout*, *Directory Structure*, *Architecture*, and *Repository Map*.

Examples of recognized instructions include `pytest`, `python -m unittest`, `npm test`, `npm run build:prod`, `make dev`, `cargo run`, and `./scripts/test.sh`. Presence and validity are separate checks. A documented but stale build command yields a stale-command error.

Checks start at the supplied root. For nested projects, use `npm --prefix web run build`, `make -C api test`, or a directly preceding `cd api && make test`. Directory changes never carry over to the next command. This is a static check for literal names and unquoted paths. It does not evaluate shell variables, generated Make targets, included Makefiles, or arbitrary shell syntax. Review these cases manually.

## JSON and exit status

`--json` emits one UTF-8 object. For example, a repository missing the instructions produces this report.

```json
{"file":"CLAUDE.md","errors":1,"warnings":0,"findings":[{"line":null,"code":"missing-file","message":"Expected CLAUDE.md at the repository root","severity":"error"}]}
```

- `file` is the relative document name. `errors` and `warnings` are integer counts.
- `findings` is an array. Each finding has a one-based integer `line` or `null` for a file-wide check, a string `code` from the table, a human-readable `message`, and a `severity` of `error` or `warning`.
- Exit 1 if there are errors. Clean reports and warning-only reports exit 0. Invalid CLI usage exits 2.
