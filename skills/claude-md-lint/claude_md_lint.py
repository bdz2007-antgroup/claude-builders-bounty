#!/usr/bin/env python3
"""claude-md-lint - check a project's CLAUDE.md for stale commands and missing essentials.

Usage:
    python3 claude_md_lint.py <repo-path> [--json] [--max-lines N]

Exit codes: 0 = no error-level findings, 1 = error-level findings, 2 = usage problem.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

VERSION = "1.0.0"

TEST_TOKENS = (
    "npm test", "npm run test", "yarn test", "yarn run test", "pnpm test", "pnpm run test",
    "bun test", "pytest", "python -m pytest", "python -m unittest", "unittest", "tox",
    "go test", "cargo test", "make test", "make check", "jest", "vitest", "mocha",
    "rspec", "rake test", "mvn test", "gradle test", "./gradlew test", "dotnet test",
    "phpunit", "ctest", "mix test",
)

BUILD_TOKENS = (
    "npm run build", "npm start", "npm run start", "npm run dev", "yarn build", "yarn dev",
    "pnpm build", "pnpm dev", "bun run build", "make", "make build", "make run", "make dev",
    "go build", "go run", "cargo build", "cargo run", "docker build", "docker compose up",
    "docker-compose up", "uvicorn", "flask run", "python -m", "python3 -m", "./gradlew",
    "./gradlew build", "mvn package", "mvn install", "dotnet run", "dotnet build", "php -s",
    "node ", "deno run", "bun run", "composer install", "poetry run",
)

LAYOUT_HEADING = re.compile(
    r"(project\s+)?(layout|structure|architecture|directory|folders?|organi[sz]ation|tree)"
    r"|repo(sitory)?\s+(layout|structure|map)"
    r"|(where|what)\s+(things|stuff|code)\s+(live|lives|are)",
    re.IGNORECASE,
)

HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```+|~~~+)")
INLINE_CODE = re.compile(r"`([^`\n]+)`")
NPM_RUN = re.compile(r"\bnpm\s+run(?:-script)?\s+([A-Za-z0-9:._/-]+)")
YARN_RUN = re.compile(r"\b(?:yarn|pnpm|bun)\s+(?:run\s+)?([A-Za-z0-9:._/-]+)")
MAKE_TARGET = re.compile(r"(?:^|[\s;&|(`$])make\s+(?:-C\s+\S+\s+)?([A-Za-z0-9][A-Za-z0-9_.-]*)")
SCRIPT_PATH = re.compile(r"(?<![\w./-])((?:\./)?(?:scripts|bin|tools)/[A-Za-z0-9_.\-/]+)")

PROSE_STOP = {
    "sure", "it", "them", "sense", "changes", "progress", "decisions", "this", "that",
    "a", "an", "the", "your", "our", "their", "its", "one", "no", "not", "more", "less",
    "sure.", "up", "out", "over", "into", "from", "to", "for", "with", "and", "or",
}


def find_claude_md(repo: Path) -> Path | None:
    for name in ("CLAUDE.md", "claude.md", "Claude.md"):
        candidate = repo / name
        if candidate.is_file():
            return candidate
    return None


def code_contexts(text: str):
    """Yield (line_number, snippet) for command-bearing contexts: fenced blocks, inline code, $-prefixed lines."""
    in_fence = False
    fence_marker = ""
    for number, line in enumerate(text.splitlines(), start=1):
        fence = FENCE.match(line)
        if fence:
            marker = fence.group(1)[0]
            if not in_fence:
                in_fence, fence_marker = True, marker
                continue
            if marker == fence_marker:
                in_fence = False
                continue
        if in_fence:
            yield number, line.strip()
            continue
        for span in INLINE_CODE.findall(line):
            yield number, span.strip()
        stripped = line.strip()
        if stripped.startswith("$ "):
            yield number, stripped[2:].strip()


def npm_scripts(repo: Path) -> set[str]:
    scripts: set[str] = set()
    for name in ("package.json",):
        path = repo / name
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        for key in ("scripts", "workspaces"):
            block = data.get(key)
            if isinstance(block, dict):
                scripts.update(block.keys())
    return scripts


def make_targets(repo: Path) -> set[str]:
    targets: set[str] = set()
    for name in ("Makefile", "makefile", "GNUmakefile"):
        path = repo / name
        if not path.is_file():
            continue
        try:
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                match = re.match(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)\s*:(?!=)", line)
                if match:
                    targets.add(match.group(1))
        except OSError:
            continue
    return targets


def check_stale_commands(text: str, repo: Path, findings: list[dict]) -> None:
    scripts = npm_scripts(repo)
    targets = make_targets(repo)
    seen: set[tuple[str, str]] = set()
    for number, snippet in code_contexts(text):
        for match in NPM_RUN.finditer(snippet):
            name = match.group(1)
            if name in {"test", "build"}:
                continue
            if name not in scripts and (name, "npm") not in seen:
                seen.add((name, "npm"))
                findings.append({
                    "level": "error",
                    "code": "stale_command",
                    "line": number,
                    "message": f"`npm run {name}` is not a script in package.json",
                })
        for match in YARN_RUN.finditer(snippet):
            tool = snippet[match.start():match.end()].split()[0]
            name = match.group(1)
            if tool == "bun" or name in {"install", "add", "remove", "run", "test", "build", "start", "dev", "dlx", "exec", "init"}:
                continue
            if name not in scripts and (name, tool) not in seen:
                seen.add((name, tool))
                findings.append({
                    "level": "error",
                    "code": "stale_command",
                    "line": number,
                    "message": f"`{tool} {name}` is not a script in package.json",
                })
        for match in MAKE_TARGET.finditer(snippet):
            name = match.group(1)
            if name.lower() in PROSE_STOP:
                continue
            if name not in targets and (name, "make") not in seen:
                seen.add((name, "make"))
                findings.append({
                    "level": "error",
                    "code": "stale_command",
                    "line": number,
                    "message": f"`make {name}` is not a target in the Makefile",
                })
        for match in SCRIPT_PATH.finditer(snippet):
            rel = match.group(1).lstrip("./")
            if not rel or rel.endswith("/"):
                continue
            if (repo / rel).exists():
                continue
            if (rel, "path") in seen:
                continue
            seen.add((rel, "path"))
            findings.append({
                "level": "error",
                "code": "stale_command",
                "line": number,
                "message": f"`{match.group(1)}` does not exist in the repo",
            })


def check_basics(text: str, findings: list[dict]) -> None:
    lowered = text.lower()
    if not any(token in lowered for token in TEST_TOKENS):
        findings.append({
            "level": "error",
            "code": "missing_test_command",
            "line": 0,
            "message": "no test command found (add e.g. `pytest` or `npm test`)",
        })
    if not any(token in lowered for token in BUILD_TOKENS):
        findings.append({
            "level": "error",
            "code": "missing_build_command",
            "line": 0,
            "message": "no build or run command found (add e.g. `make` or `npm run dev`)",
        })
    headings = [match.group(2) for match in (HEADING.match(line) for line in text.splitlines()) if match]
    if not any(LAYOUT_HEADING.search(heading) for heading in headings):
        findings.append({
            "level": "warning",
            "code": "missing_layout_section",
            "line": 0,
            "message": "no project-layout section found (add a 'Project layout' heading)",
        })


def check_bloat(text: str, findings: list[dict], max_lines: int) -> None:
    lines = text.splitlines()
    if len(lines) > max_lines:
        findings.append({
            "level": "warning",
            "code": "too_long",
            "line": max_lines + 1,
            "message": f"file is {len(lines)} lines, over the {max_lines}-line budget",
        })
    seen: dict[str, int] = {}
    for number, line in enumerate(lines, start=1):
        match = HEADING.match(line)
        if not match:
            continue
        key = re.sub(r"[^a-z0-9 ]", "", match.group(2).lower()).strip()
        key = re.sub(r"\s+", " ", key)
        if not key:
            continue
        if key in seen:
            findings.append({
                "level": "warning",
                "code": "duplicate_heading",
                "line": number,
                "message": f"heading '{match.group(2)}' repeats line {seen[key]}",
            })
        else:
            seen[key] = number


def lint(repo: Path, max_lines: int = 200) -> dict:
    findings: list[dict] = []
    md = find_claude_md(repo)
    if md is None:
        findings.append({
            "level": "error",
            "code": "missing_claude_md",
            "line": 0,
            "message": "no CLAUDE.md at the repo root",
        })
        text = ""
    else:
        text = md.read_text(encoding="utf-8", errors="replace")
        check_stale_commands(text, repo, findings)
        check_basics(text, findings)
        check_bloat(text, findings, max_lines)

    findings.sort(key=lambda item: (item["line"] or 0, item["code"]))
    errors = sum(1 for item in findings if item["level"] == "error")
    warnings = sum(1 for item in findings if item["level"] == "warning")
    return {
        "version": VERSION,
        "path": str(repo),
        "file": md.name if md else None,
        "max_lines": max_lines,
        "summary": {"errors": errors, "warnings": warnings, "findings": len(findings)},
        "findings": findings,
    }


def render(report: dict) -> str:
    target = report["file"] or "CLAUDE.md"
    out: list[str] = []
    for item in report["findings"]:
        where = f"{target}:{item['line']}" if item["line"] else target
        out.append(f"{where}: {item['level']}: {item['message']} [{item['code']}]")
    summary = report["summary"]
    out.append(
        f"{summary['errors']} error(s), {summary['warnings']} warning(s) in {report['path']}"
    )
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="claude-md-lint",
        description="Check a repo's CLAUDE.md for stale commands, missing essentials and bloat.",
    )
    parser.add_argument("repo", nargs="?", default=".", help="path to the repository root")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    parser.add_argument(
        "--max-lines", type=int, default=200, help="line budget before the file is flagged (default 200)"
    )
    parser.add_argument("--version", action="version", version=f"claude-md-lint {VERSION}")
    args = parser.parse_args(argv)

    repo = Path(args.repo).expanduser()
    if not repo.is_dir():
        print(f"claude-md-lint: not a directory: {repo}", file=sys.stderr)
        return 2

    report = lint(repo, max_lines=args.max_lines)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(render(report))
    return 1 if report["summary"]["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
