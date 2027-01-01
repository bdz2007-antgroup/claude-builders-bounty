# claude-md-lint 🤖

`claude-md-lint` is a lightweight Python 3 linter for Claude Code `CLAUDE.md` instruction files. It prevents instruction drift by checking for stale commands, missing essential sections, and document bloat.

## Installation & Requirements

- Python 3.8+ (stdlib only, no external dependencies).

## Usage

```bash
python3 claude_md_lint.py <repo-path>
```

To output machine-readable JSON:

```bash
python3 claude_md_lint.py <repo-path> --json
```

## Sample Output

```text
=== CLAUDE.md Lint Report ===
Repo Path: /path/to/repo
CLAUDE.md: /path/to/repo/CLAUDE.md
Errors: 1 | Warnings: 1
----------------------------------------
[ERROR] (stale_command) line 12: Stale npm/package script reference 'build-prod' not defined in package.json.
[WARNING] (bloat): CLAUDE.md has 215 lines, which exceeds the recommended 200-line limit.
----------------------------------------
Result: FAILED
```

## JSON Output Schema (`--json`)

```json
{
  "repo_path": "/string",
  "claude_md_path": "/string or null",
  "exists": true,
  "summary": {
    "errors": 0,
    "warnings": 1,
    "passed": true
  },
  "findings": [
    {
      "check": "bloat",
      "severity": "warning",
      "message": "CLAUDE.md has 215 lines...",
      "line": null
    }
  ]
}
```

## Checks

1. **Stale Commands**: `npm run <x>`, `make <x>`, `./scripts/...`
2. **Missing Basics**: Test command, build/run command, project layout section
3. **Bloat**: >200 lines, duplicated headings
