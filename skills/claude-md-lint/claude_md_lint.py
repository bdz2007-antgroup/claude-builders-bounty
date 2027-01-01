"""Static CLAUDE.md checks. Never invoke a shell or import target code."""
import argparse
import json
import re
from pathlib import Path

COMMAND = re.compile(
    r"(?<![\w./-])(?:npm\s+run(?:-script)?\s+(?:--silent\s+)?(?P<npm>[\w:@./-]+)"
    r"|make\s+(?:-[\w]+\s+)*(?P<make>[\w./-]+)"
    r"|(?P<script>\./scripts/[\w./-]+))"
)
HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.+?)\s*#*\s*$")
LAYOUT = re.compile(r"\b(layout|structure|architecture|directory tree|file tree)\b")
TEST = re.compile(r"\b(?:pytest|unittest|vitest|jest|rspec|go test|cargo test|npm (?:test|t)|mvn test|(?:yarn|pnpm|bun) test|gradlew? test)\b")
RUN = re.compile(r"\b(?:npm start|(?:pnpm|yarn|bun) (?:start|dev|build)|cargo (?:run|build)|go (?:run|build)|cmake --build|docker compose up|mvn package|gradlew? build)\b|(?:^|\s)(?:python3?|node)\s+(?:-m\s+(?!(?:pytest|unittest)\b))?[\w./][\w./-]*")


def lint(root):
    findings = []

    def add(code, line, message, level="error"):
        findings.append(dict(code=code, line=line, message=message, level=level))

    def read(name):
        path = root / name
        if path.is_symlink() or not path.is_file():
            return None
        return path.read_text(encoding="utf-8-sig")

    doc = read("CLAUDE.md")
    if doc is None:
        add("missing-file", 0, "No regular CLAUDE.md at repository root")
        return findings

    scripts = {}
    package = read("package.json")
    if package is not None:
        try:
            data = json.loads(package)
            scripts = data.get("scripts", {}) if isinstance(data, dict) else None
            if not isinstance(scripts, dict):
                raise ValueError
        except ValueError:
            add("invalid-package", 0, "Cannot read scripts from package.json")
            scripts = {}

    targets = set()
    for row in (read("Makefile") or "").splitlines():
        if not row.startswith("\t") and re.match(r"^[ \w./-]+:(?!=)", row):
            targets.update(row.split(":", 1)[0].split())

    lines = doc.splitlines()
    headings = {}
    fence = None
    layout = test = run = False
    for number, row in enumerate(lines, 1):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", row)
        if marker:
            token = marker[1]
            if not fence:
                fence = token
            elif token.startswith(fence) and not row[marker.end():].strip():
                fence = None
            continue
        heading = HEADING.match(row)
        if heading and not fence:
            title = " ".join(heading[1].casefold().split())
            layout |= bool(LAYOUT.search(title))
            if title in headings:
                add("duplicate-heading", number, f"Heading repeats line {headings[title]}", "warning")
            else:
                headings[title] = number

        row = re.sub(r"\bmake (?:a backup|sure that)\b", "", row)
        text = row.replace("`", " ")
        test |= bool(TEST.search(text))
        run |= bool(RUN.search(text))
        for match in COMMAND.finditer(text):
            kind = match.lastgroup
            name = match[kind].rstrip(".")
            if kind == "npm":
                valid = isinstance(scripts.get(name), str)
            elif kind == "make":
                valid = name in targets
            else:
                path = root / name
                valid = (path.resolve().is_relative_to(root)
                         and path.is_file() and ".." not in path.parts)
            if not valid:
                add("stale-" + kind, number, f"Not found: {match[0].rstrip('.')}")
                continue
            words = set(re.split(r"[:./_-]+", name.casefold()))
            test |= bool(words & {"test", "tests", "check", "pytest"})
            run |= bool(words & {"run", "build", "start", "dev", "serve"})

    for found, key, label in [(test, "test", "test command"),
                              (run, "run", "build/run command"),
                              (layout, "layout", "project layout heading")]:
        if not found:
            add("missing-" + key, 0, "Missing " + label)
    if len(lines) > 200:
        add("long-file", 201, f"{len(lines)} lines exceeds 200", "warning")
    return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        findings = lint(args.root.resolve())
    except (OSError, RuntimeError, UnicodeError):
        findings = [dict(code="read-error", level="error", line=0,
                         message="Cannot read project files as UTF-8")]
    errors = sum(item["level"] == "error" for item in findings)
    if args.json:
        print(json.dumps(dict(errors=errors, findings=findings)))
    else:
        for item in findings:
            print("{level} {code} L{line}: {message}".format(**item))
        print(f"{errors} errors, {len(findings) - errors} warnings")
    return int(errors > 0)


if __name__ == "__main__":
    raise SystemExit(main())
