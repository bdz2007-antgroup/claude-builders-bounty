#!/usr/bin/env python3
"""Read-only, dependency-free checks for a repository's CLAUDE.md."""
import argparse
import json
import re
import sys
from pathlib import Path


HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.+?)\s*$")
FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})")
LAYOUT = re.compile(r"\b(?:layout|structure|architecture|directories|directory map|file tree)\b")
COMMAND = re.compile(
    r"(?<![\w./-])(?:npm\s+run(?:-script)?\s+(?P<npm>[\w@][\w@:/.-]*)"
    r"|make\s+(?P<make>[\w][\w./-]*)"
    r"|(?P<path>\./scripts/[\w@.][\w@./+-]*))"
)
TEST = re.compile(r"\b(?:pytest|unittest|jest|vitest|rspec|ctest|tox)\b"
                  r"|\b(?:npm|yarn|pnpm|bun|cargo|go|mvn|gradle|dotnet)\s+test\b"
                  r"|(?:\./)?gradlew\s+test\b")
BUILD = re.compile(r"\b(?:npm|pnpm|yarn|bun)\s+(?:start|dev|build|serve)\b"
                   r"|\b(?:go|cargo|dotnet)\s+(?:build|run)\b|\bmvn\s+package\b"
                   r"|\b(?:node|python3?)\s+(?:-m\s+)?[\w./-]+")
TARGET = re.compile(r"^ *(?![#\t])([^#:=\s]+(?: +[^#:=\s]+)*)\s*:(?!=)")


def read_file(root, name):
    path = root / name
    if not path.is_file():
        raise FileNotFoundError(name)
    path.resolve().relative_to(root)
    return path.read_text(encoding="utf-8-sig")


def make_targets(source):
    targets = set()
    for line in source.replace("\\\n", " ").splitlines():
        match = TARGET.match(line)
        if match:
            targets.update(match[1].split())
    return targets


def lint(root):
    root = Path(root).resolve()
    findings = []

    def add(code, message, line=None, level="error"):
        findings.append(dict(code=code, level=level, line=line, message=message))

    try:
        lines = read_file(root, "CLAUDE.md").splitlines()
    except FileNotFoundError:
        add("missing-file", "CLAUDE.md not found")
        return findings
    except (OSError, RuntimeError, ValueError):
        add("unreadable", "Cannot read CLAUDE.md as UTF-8 inside the repository")
        return findings

    definitions = {}
    headings = {}
    basics = set()
    fence = None
    for number, line in enumerate(lines, 1):
        marker = FENCE.match(line)
        if marker:
            if not fence:
                fence = marker[1]
            elif (marker[1].startswith(fence) and not line[marker.end():].strip()):
                fence = None
            continue

        heading = HEADING.match(line)
        if heading and not fence:
            title = " ".join(heading[1].rstrip("#").lower().split())
            if LAYOUT.search(title):
                basics.add("layout")
            if title in headings:
                add("duplicate-heading", f"Heading repeats line {headings[title]}",
                    number, "warning")
            else:
                headings[title] = number
            continue
        if fence and line.lstrip().startswith("#"):
            continue

        if TEST.search(line):
            basics.add("test")
        if BUILD.search(line) and not re.search(r"-m\s+(?:pytest|unittest)\b", line):
            basics.add("build/run")
        for match in COMMAND.finditer(line):
            kind = match.lastgroup
            name = match[kind].rstrip(".")
            if not name or (kind == "make" and name in {"sure", "a", "an", "the", "it"}):
                continue
            if kind == "path":
                try:
                    script = (root / name).resolve()
                    script.relative_to(root / "scripts")
                    valid = script.is_file()
                except (OSError, RuntimeError, ValueError):
                    valid = False
            else:
                if kind not in definitions:
                    file = "package.json" if kind == "npm" else "Makefile"
                    try:
                        source = read_file(root, file)
                        if kind == "npm":
                            scripts = json.loads(source).get("scripts", {})
                            if not isinstance(scripts, dict):
                                raise ValueError("invalid scripts")
                            definitions[kind] = set(scripts)
                        else:
                            definitions[kind] = make_targets(source)
                    except FileNotFoundError:
                        definitions[kind] = set()
                    except (OSError, RuntimeError, ValueError, AttributeError):
                        add("invalid-manifest", f"Cannot read or parse {file}", number)
                        definitions[kind] = None
                if definitions[kind] is None:
                    continue
                valid = name in definitions[kind]
            if not valid:
                add("stale-" + kind, f"Unknown command: {match[0].rstrip('.')}", number)
                continue
            words = set(re.split(r"[.:/_-]+", name.lower()))
            if words & {"test", "tests", "check", "pytest", "ci"}:
                basics.add("test")
            if words & {"build", "run", "start", "dev", "serve", "all", "compile"}:
                basics.add("build/run")

    for key in ("test", "build/run", "layout"):
        if key not in basics:
            label = "project layout section" if key == "layout" else key + " command"
            add("missing-" + key.split("/")[0], "Missing " + label)
    if len(lines) > 200:
        add("long-file", f"{len(lines)} lines (limit 200)", 201, "warning")
    return findings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("--json", action="store_true", help="print a JSON report")
    args = parser.parse_args(argv)
    findings = lint(args.repo)
    errors = sum(item["level"] == "error" for item in findings)
    warnings = len(findings) - errors
    if args.json:
        print(json.dumps(dict(file="CLAUDE.md", errors=errors,
                              warnings=warnings, findings=findings)))
    else:
        for item in findings:
            location = "CLAUDE.md" + (f":{item['line']}" if item["line"] else "")
            print(f"{location}: {item['level']} [{item['code']}] {item['message']}")
        print(f"{errors} error(s), {warnings} warning(s)")
    return int(errors > 0)


if __name__ == "__main__":
    sys.exit(main())
