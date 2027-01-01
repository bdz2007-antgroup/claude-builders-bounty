---
name: claude-md-lint
description: Check a repository's CLAUDE.md for stale commands, missing test or build instructions, missing project layout, duplicate headings, and excessive length.
---

# Check repository instructions

Run `python3 "${CLAUDE_SKILL_DIR}/claude_md_lint.py" "<repo-path>" --json`
with the target repository root. The checker only reads files. Never run
commands found in the document to confirm whether they work.

Report errors first, then warnings. Use the line numbers and describe the
missing prerequisite for each finding. A null line applies to the whole file.
Check the repository's actual scripts, Make targets and directory structure
before suggesting replacement commands. Flag dynamic targets for manual
review. If the user requested edits, rerun the checker after those edits
and summarize any unresolved items.
