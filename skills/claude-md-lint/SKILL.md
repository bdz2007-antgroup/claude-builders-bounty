# SKILL: claude-md-lint

Lint a project's `CLAUDE.md` for stale commands, missing essentials (test/build instructions, project layout), and bloat (excessive line count or duplicated headings).

## Usage

```bash
python3 skills/claude-md-lint/claude_md_lint.py <repo-path>
```

### Options

- `--json`: Output machine-readable JSON report.
- Exit code `0` when no errors exist (may have warnings).
- Exit code `1` when error-level findings exist or CLAUDE.md is missing.

## Checks Performed

1. **Stale Commands**: Verifies that referenced `npm run <x>` scripts exist in `package.json`, `make <x>` targets exist in `Makefile`, and referenced `./scripts/...` paths exist on disk.
2. **Missing Basics**: Ensures `CLAUDE.md` includes test instructions, build/run instructions, and a project layout / directory structure section.
3. **Bloat**: Detects `CLAUDE.md` files exceeding 200 lines or containing duplicated markdown headings.
