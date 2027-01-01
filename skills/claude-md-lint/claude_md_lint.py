#!/usr/bin/env python3
"""Lint a project's CLAUDE.md for stale commands and missing essentials.

Usage:
    python3 claude_md_lint.py <repo-path> [--json] [--strict]
                                [--max-lines N]

The linter is read-only: it parses CLAUDE.md, package.json and Makefiles as
text and never executes anything found in the repository. Standard library
only, Python 3.9+.

Checks
------
Errors (exit code 1):
  * missing-claude-md   no CLAUDE.md (or .claude/CLAUDE.md) in the repo
  * stale-npm-script    `npm run <x>` (also yarn/pnpm/bun, `npm test` /
                        `npm start`) where <x> is not in package.json
  * stale-make-target   `make <x>` where <x> is not a Makefile target
  * stale-script-path   `./scripts/...` (or `bash scripts/...` etc.)
                        referenced but not present on disk
  * missing-test-command / missing-build-or-run-command /
    missing-project-layout
                        no recognisable test command, build/run command,
                        or project-layout section

Warnings (exit code stays 0 unless --strict):
  * file-too-long       more than --max-lines lines (default 200)
  * duplicate-heading   same heading level and text repeated
  * script-not-executable
                        a directly invoked ./scripts/... file lacks +x
  * invalid-package-json
                        package.json cannot be parsed, so npm scripts in
                        that directory could not be verified (they are
                        not reported as stale)

Exit codes: 0 = no errors, 1 = error-level findings (or warnings under
--strict), 2 = usage error / path does not exist.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

DEFAULT_MAX_LINES = 200
MAKEFILE_NAMES = ("GNUmakefile", "makefile", "Makefile")
CLAUDE_MD_CANDIDATES = ("CLAUDE.md", ".claude/CLAUDE.md")


@dataclass
class Finding:
    severity: str  # "error" | "warning"
    code: str
    message: str
    line: Optional[int] = None

    def to_dict(self) -> dict:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "line": self.line,
        }


@dataclass
class Report:
    repo: str
    file: Optional[str]
    findings: List[Finding] = field(default_factory=list)

    @property
    def errors(self) -> int:
        return sum(1 for f in self.findings if f.severity == "error")

    @property
    def warnings(self) -> int:
        return sum(1 for f in self.findings if f.severity == "warning")

    @property
    def ok(self) -> bool:
        return self.errors == 0

    def sorted_findings(self) -> List[Finding]:
        # Line-numbered findings first, in line order; file-level findings
        # (line is None) last. Ties break by severity then code so the
        # output is deterministic.
        return sorted(
            self.findings,
            key=lambda f: (
                f.line is None,
                f.line or 0,
                0 if f.severity == "error" else 1,
                f.code,
                f.message,
            ),
        )

    def to_dict(self) -> dict:
        return {
            "repo": self.repo,
            "file": self.file,
            "ok": self.ok,
            "summary": {
                "errors": self.errors,
                "warnings": self.warnings,
                "total": len(self.findings),
            },
            "findings": [f.to_dict() for f in self.sorted_findings()],
        }


# --------------------------------------------------------------------------
# Markdown structure
# --------------------------------------------------------------------------

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")


def iter_lines(text: str) -> List[Tuple[int, str, bool]]:
    """Yield (lineno, line, in_fenced_block) for every line."""
    out = []
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        if _FENCE_RE.match(line):
            out.append((lineno, line, in_fence))
            in_fence = not in_fence
            continue
        out.append((lineno, line, in_fence))
    return out


def normalize_heading(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)  # images
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)  # links
    text = text.strip().strip("#").strip()
    text = re.sub(r"^\d+(?:\.\d+)*[.)]?\s+", "", text)  # "1.2 Setup" -> "Setup"
    text = re.sub(r"[^\w\s-]", "", text.lower(), flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def parse_headings(lines: List[Tuple[int, str, bool]]) -> List[Tuple[int, int, str]]:
    """Return (lineno, level, normalized_text) for headings outside fences."""
    headings = []
    for lineno, line, in_fence in lines:
        if in_fence:
            continue
        match = _HEADING_RE.match(line)
        if match:
            headings.append(
                (lineno, len(match.group(1)), normalize_heading(match.group(2)))
            )
    return headings


def command_segments(line: str, in_fence: bool) -> List[str]:
    """Parts of a line that are plausibly shell commands.

    `make` in ordinary prose ("make sure ...") must not be read as a Make
    invocation, so Make and interpreter checks only look inside fenced
    blocks, inline code spans, or lines that start with a command
    (optionally after a bullet or a `$` prompt).
    """
    if in_fence:
        return [line]
    segments = _INLINE_CODE_RE.findall(line)
    stripped = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line).strip()
    stripped = re.sub(r"^\$\s+", "", stripped)
    if re.match(r"^(?:make|bash|sh|zsh|python3?|node|ruby|perl|\./)\b", stripped):
        segments.append(stripped)
    return segments


# --------------------------------------------------------------------------
# package.json / Makefile parsing (text only, nothing is executed)
# --------------------------------------------------------------------------


class ManifestCache:
    """Lazily parsed package.json scripts and Makefile targets, per dir."""

    def __init__(self, repo: Path, report: Report) -> None:
        self.repo = repo
        self.report = report
        self._scripts: Dict[Path, Optional[Set[str]]] = {}
        self._targets: Dict[Path, Optional[Set[str]]] = {}
        self._warned_invalid: Set[Path] = set()

    def npm_scripts(self, directory: Path) -> Optional[Set[str]]:
        """Script names, or None when there is no usable package.json.

        Returns an empty set when package.json exists but defines no
        scripts; returns None (after one warning) when it is malformed,
        so callers do not report unverifiable commands as stale.
        """
        if directory in self._scripts:
            return self._scripts[directory]
        manifest = directory / "package.json"
        result: Optional[Set[str]]
        if not manifest.is_file():
            result = set()  # no manifest: every referenced script is stale
        else:
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
                scripts = data.get("scripts") if isinstance(data, dict) else None
                result = set(scripts) if isinstance(scripts, dict) else set()
            except (ValueError, UnicodeDecodeError, OSError):
                result = None
                if directory not in self._warned_invalid:
                    self._warned_invalid.add(directory)
                    rel = _relative(manifest, self.repo)
                    self.report.findings.append(
                        Finding(
                            "warning",
                            "invalid-package-json",
                            f"{rel} is not valid JSON; npm scripts there "
                            "could not be verified",
                        )
                    )
        self._scripts[directory] = result
        return result

    def make_targets(self, directory: Path) -> Optional[Set[str]]:
        """Target names, or None when the directory has no Makefile."""
        if directory in self._targets:
            return self._targets[directory]
        makefile = next(
            (directory / name for name in MAKEFILE_NAMES
             if (directory / name).is_file()),
            None,
        )
        result = (
            None if makefile is None
            else _parse_makefile(makefile, depth=0, seen=set())
        )
        self._targets[directory] = result
        return result


_RULE_RE = re.compile(r"^([A-Za-z0-9_.\-][\w.\- ]*?)\s*:(?!=)(.*)$")
_INCLUDE_RE = re.compile(r"^-?include\s+(.+)$")


def _parse_makefile(path: Path, depth: int, seen: Set[Path]) -> Set[str]:
    targets: Set[str] = set()
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    if resolved in seen or depth > 3:
        return targets
    seen.add(resolved)
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return targets
    for raw in text.splitlines():
        if raw.startswith(("\t", " ")):
            continue  # recipe line
        line = raw.split("#", 1)[0].rstrip()
        if not line:
            continue
        include = _INCLUDE_RE.match(line)
        if include and depth < 3:
            for name in include.group(1).split():
                if "$" in name:
                    continue  # variable include, cannot resolve statically
                targets |= _parse_makefile(path.parent / name, depth + 1, seen)
            continue
        match = _RULE_RE.match(line)
        if not match:
            continue
        names, rest = match.group(1).split(), match.group(2)
        if names == [".PHONY"]:
            targets.update(rest.split())
            continue
        for name in names:
            if "%" not in name and not name.startswith("."):
                targets.add(name)
    return targets


def _relative(path: Path, repo: Path) -> str:
    try:
        return str(path.resolve().relative_to(repo.resolve()))
    except (ValueError, OSError):
        return str(path)


# --------------------------------------------------------------------------
# Command reference extraction
# --------------------------------------------------------------------------

# `npm run build`, `yarn --cwd web run test` is intentionally not handled;
# --prefix (npm/pnpm) and a preceding `cd dir &&` are.
_NPM_RUN_RE = re.compile(
    r"\b(npm|yarn|pnpm|bun)\s+(?:--prefix\s+(\S+)\s+)?run\s+"
    r"([A-Za-z0-9][\w:.\-]*)"
)
_NPM_SHORTHAND_RE = re.compile(r"\bnpm\s+(test|start|restart|stop)\b")
_CD_RE = re.compile(r"\bcd\s+([^\s;&|]+)\s*&&")
_MAKE_RE = re.compile(r"\bmake\b([^\n;|&`]*)")
_SCRIPT_PATH_RE = re.compile(r"(?<![\w/])(\./scripts/[A-Za-z0-9_.\-/]+)")
_INTERPRETER_SCRIPT_RE = re.compile(
    r"\b(?:bash|sh|zsh|python3?|node|ruby|perl)\s+"
    r"((?:\./)?(?:scripts|bin|tools)/[A-Za-z0-9_.\-/]+)"
)
_BARE_SCRIPT_RE = re.compile(
    r"(?<![\w/])((?:scripts|bin)/[A-Za-z0-9_.\-/]+\.[A-Za-z0-9]+)"
)
_PLACEHOLDER_CHARS = set("<>${}*")


def _clean_path(raw: str) -> str:
    return raw.rstrip(".,;:)]}\"'`")


def _base_dir(repo: Path, line: str, command_start: int) -> Path:
    """Directory a command runs in, honouring a preceding `cd dir &&`."""
    base = repo
    for match in _CD_RE.finditer(line, 0, command_start):
        target = _clean_path(match.group(1))
        if not _PLACEHOLDER_CHARS & set(target):
            base = (repo / target).resolve() if not os.path.isabs(target) else Path(target)
    return base


def check_npm_references(
    repo: Path, lines, cache: ManifestCache, report: Report
) -> None:
    for lineno, line, _ in lines:
        seen: Set[Tuple[str, str]] = set()
        refs: List[Tuple[int, str, Optional[str], str]] = []
        for m in _NPM_RUN_RE.finditer(line):
            refs.append((m.start(), m.group(1), m.group(2), m.group(3)))
        for m in _NPM_SHORTHAND_RE.finditer(line):
            # `npm run test` is already captured above; avoid double count.
            if line[max(0, m.start() - 4):m.start()].endswith("run "):
                continue
            refs.append((m.start(), "npm", None, m.group(1)))
        for start, tool, prefix, script in refs:
            if _PLACEHOLDER_CHARS & set(script):
                continue
            directory = _base_dir(repo, line, start)
            if prefix and not _PLACEHOLDER_CHARS & set(prefix):
                directory = (directory / _clean_path(prefix)).resolve()
            key = (str(directory), script)
            if key in seen:
                continue
            seen.add(key)
            scripts = cache.npm_scripts(directory)
            if scripts is None or script in scripts:
                continue
            where = _relative(directory / "package.json", repo)
            if (directory / "package.json").is_file():
                message = (
                    f"`{tool} run {script}` is not defined in {where} "
                    f"(scripts: {', '.join(sorted(scripts)) or 'none'})"
                )
            else:
                message = f"`{tool} run {script}` but there is no {where}"
            report.findings.append(
                Finding("error", "stale-npm-script", message, lineno)
            )


def _parse_make_args(args: str) -> Tuple[Optional[str], List[str]]:
    """Split `make` arguments into (directory from -C, target names)."""
    directory: Optional[str] = None
    targets: List[str] = []
    tokens = [t.strip("`'\"") for t in args.split()]
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token == "-C" and i + 1 < len(tokens):
            directory = tokens[i + 1]
            i += 2
            continue
        if token.startswith("-C") and len(token) > 2:
            directory = token[2:]
        elif token in ("-f", "--file", "-j", "--jobs", "-o", "-W"):
            i += 1  # skip this flag's value too
        elif token.startswith("-") or "=" in token or token.isdigit():
            pass  # flag, VAR=value, or a bare -j count
        elif re.fullmatch(r"[A-Za-z0-9][\w.\-/]*", token):
            targets.append(token)
        i += 1
    return directory, targets


def check_make_references(
    repo: Path, lines, cache: ManifestCache, report: Report
) -> None:
    for lineno, line, in_fence in lines:
        seen: Set[Tuple[str, str]] = set()
        for segment in command_segments(line, in_fence):
            for match in _MAKE_RE.finditer(segment):
                subdir, targets = _parse_make_args(match.group(1))
                # "make sure ..." / "make it ..." at the start of a prose
                # line is English, not a Make invocation.
                if targets and targets[0] in {
                    "sure", "certain", "it", "this", "that", "a", "an",
                    "the", "use", "changes", "change",
                }:
                    continue
                directory = _base_dir(repo, segment, match.start())
                if subdir and not _PLACEHOLDER_CHARS & set(subdir):
                    directory = (directory / _clean_path(subdir)).resolve()
                for target in targets:
                    key = (str(directory), target)
                    if key in seen:
                        continue
                    seen.add(key)
                    known = cache.make_targets(directory)
                    if known is not None and target in known:
                        continue
                    if known is None:
                        message = (
                            f"`make {target}` but there is no Makefile in "
                            f"{_relative(directory, repo) or '.'}"
                        )
                    else:
                        message = (
                            f"`make {target}` is not a target in "
                            f"{_relative(directory, repo)}/Makefile"
                        )
                    report.findings.append(
                        Finding("error", "stale-make-target", message, lineno)
                    )


def check_script_paths(repo: Path, lines, report: Report) -> None:
    for lineno, line, in_fence in lines:
        refs: Dict[str, bool] = {}  # path -> invoked directly (needs +x)
        for match in _SCRIPT_PATH_RE.finditer(line):
            refs[_clean_path(match.group(1))] = True
        for segment in command_segments(line, in_fence):
            for match in _INTERPRETER_SCRIPT_RE.finditer(segment):
                refs.setdefault(_clean_path(match.group(1)), False)
            for match in _BARE_SCRIPT_RE.finditer(segment):
                refs.setdefault(_clean_path(match.group(1)), True)
        for raw, direct in sorted(refs.items()):
            if _PLACEHOLDER_CHARS & set(raw) or raw.endswith("/"):
                continue
            candidate = (repo / raw).resolve() if not os.path.isabs(raw) else Path(raw)
            if not candidate.exists():
                report.findings.append(
                    Finding(
                        "error",
                        "stale-script-path",
                        f"`{raw}` is referenced but does not exist",
                        lineno,
                    )
                )
            elif direct and candidate.is_file() and not os.access(candidate, os.X_OK):
                report.findings.append(
                    Finding(
                        "warning",
                        "script-not-executable",
                        f"`{raw}` exists but is not executable (chmod +x)",
                        lineno,
                    )
                )


# --------------------------------------------------------------------------
# Missing essentials and bloat
# --------------------------------------------------------------------------

_TEST_PATTERNS = [
    r"\bpytest\b", r"\bunittest\b", r"\bjest\b", r"\bvitest\b",
    r"\bmocha\b", r"\brspec\b", r"\bphpunit\b",
    r"\b(?:go|cargo|dotnet|mix|swift|deno|mvn|gradle)\s+test\b",
    r"\b(?:npm|yarn|pnpm|bun)\s+(?:run\s+)?test\b",
    r"\bmake\s+(?:test|check)\b",
    r"\btox\b", r"\bnox\b",
]
_BUILD_RUN_PATTERNS = [
    r"\b(?:npm|yarn|pnpm|bun)\s+(?:run\s+)?(?:build|start|dev|serve|preview)\b",
    r"\bmake\s+(?:build|run|all|dev|serve|start)\b",
    r"\b(?:cargo|go|dotnet)\s+(?:build|run)\b",
    r"\bdocker(?:\s+compose|-compose)\s+up\b",
    r"\bpython3?\s+(?:-m\s+[\w.]+\b|[\w./\-]+\.py\b)",
    r"\bnode\s+[\w./\-]+\.(?:js|mjs|cjs)\b",
    r"\b(?:uvicorn|gunicorn|flask\s+run|rails\s+server)\b",
    r"\bmanage\.py\s+runserver\b",
    r"\bgradle\s+build\b", r"\bmvn\s+(?:package|install)\b",
]
_LAYOUT_HEADING_WORDS = (
    "layout", "structure", "architecture", "director", "codebase",
    "project map", "repository map", "仓库结构", "项目结构", "目录结构",
    "ディレクトリ", "構成",
)


def check_missing_basics(
    text: str, headings: List[Tuple[int, int, str]], report: Report
) -> None:
    if not any(re.search(p, text) for p in _TEST_PATTERNS):
        report.findings.append(
            Finding(
                "error",
                "missing-test-command",
                "no test command found (e.g. `npm test`, `pytest`, "
                "`make test`)",
            )
        )
    has_build_run = any(re.search(p, text) for p in _BUILD_RUN_PATTERNS)
    if not has_build_run:
        # A bare `make` in a command context builds the default target.
        has_build_run = bool(
            re.search(r"(?:^|\n)\s*(?:\$\s*)?make\s*(?:\n|$)", text)
        )
    if not has_build_run:
        report.findings.append(
            Finding(
                "error",
                "missing-build-or-run-command",
                "no build or run command found (e.g. `npm run build`, "
                "`make build`, `python3 main.py`)",
            )
        )
    has_layout = any(
        word in heading for _, _, heading in headings
        for word in _LAYOUT_HEADING_WORDS
    ) or "├──" in text or "└──" in text
    if not has_layout:
        report.findings.append(
            Finding(
                "error",
                "missing-project-layout",
                "no project-layout section found (add a heading such as "
                "'## Project layout' describing the main directories)",
            )
        )


def check_bloat(
    lines, headings: List[Tuple[int, int, str]], max_lines: int, report: Report
) -> None:
    total = len(lines)
    if total > max_lines:
        report.findings.append(
            Finding(
                "warning",
                "file-too-long",
                f"CLAUDE.md is {total} lines (limit {max_lines}); "
                "consider trimming or splitting into linked docs",
                max_lines + 1,
            )
        )
    first_seen: Dict[Tuple[int, str], int] = {}
    for lineno, level, heading in headings:
        if not heading:
            continue
        key = (level, heading)
        if key in first_seen:
            report.findings.append(
                Finding(
                    "warning",
                    "duplicate-heading",
                    f"heading '{heading}' repeats line {first_seen[key]}",
                    lineno,
                )
            )
        else:
            first_seen[key] = lineno


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------


def lint(repo: Path, max_lines: int = DEFAULT_MAX_LINES) -> Report:
    """Lint the CLAUDE.md under *repo* (or *repo* itself if it is a file)."""
    if repo.is_file():
        claude_md: Optional[Path] = repo
        repo_root = repo.parent
    else:
        repo_root = repo
        claude_md = next(
            (repo / name for name in CLAUDE_MD_CANDIDATES
             if (repo / name).is_file()),
            None,
        )
    report = Report(
        repo=str(repo_root),
        file=_relative(claude_md, repo_root) if claude_md else None,
    )
    if claude_md is None:
        report.findings.append(
            Finding(
                "error",
                "missing-claude-md",
                "no CLAUDE.md (or .claude/CLAUDE.md) found in the repo root",
            )
        )
        return report

    text = claude_md.read_text(encoding="utf-8-sig", errors="replace")
    lines = iter_lines(text)
    headings = parse_headings(lines)
    cache = ManifestCache(repo_root, report)

    check_npm_references(repo_root, lines, cache, report)
    check_make_references(repo_root, lines, cache, report)
    check_script_paths(repo_root, lines, report)
    check_missing_basics(text, headings, report)
    check_bloat(lines, headings, max_lines, report)
    return report


def format_text(report: Report) -> str:
    label = report.file or "CLAUDE.md"
    out = []
    for finding in report.sorted_findings():
        location = f"{label}:{finding.line}" if finding.line else label
        out.append(
            f"{location}: {finding.severity} [{finding.code}] {finding.message}"
        )
    out.append(f"{report.errors} error(s), {report.warnings} warning(s)")
    return "\n".join(out)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="claude_md_lint.py",
        description="Lint a repo's CLAUDE.md for stale commands, missing "
        "essentials, and bloat. Read-only; executes nothing.",
    )
    parser.add_argument(
        "repo", nargs="?", default=".",
        help="repo root containing CLAUDE.md (default: current directory)",
    )
    parser.add_argument(
        "--json", action="store_true",
        help="print machine-readable JSON (schema in README.md)",
    )
    parser.add_argument(
        "--strict", action="store_true",
        help="exit 1 on warnings as well as errors",
    )
    parser.add_argument(
        "--max-lines", type=int, default=DEFAULT_MAX_LINES, metavar="N",
        help=f"line limit before a bloat warning (default {DEFAULT_MAX_LINES})",
    )
    args = parser.parse_args(argv)

    repo = Path(args.repo).expanduser()
    if not repo.exists():
        print(f"claude_md_lint: no such path: {args.repo}", file=sys.stderr)
        return 2

    report = lint(repo.resolve(), max_lines=args.max_lines)
    if args.json:
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    else:
        print(format_text(report))
    if report.errors or (args.strict and report.warnings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
