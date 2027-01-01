"""Check CLAUDE.md against local files without running project code."""
import argparse
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})")
HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.+?)\s*$")
LAYOUT = re.compile(
    r"\b(?:layout|structure|architecture|directories|"
    r"(?:directory|file|project|repo(?:sitory)?|code(?:base)?) (?:tree|map))\b"
)
COMMAND = re.compile(
    r"(?<![\w./-])(?:"
    r"npm\s+(?:--prefix(?:=|\s+)(?P<prefix>[\w./-]+)\s+)?run(?:-script)?\s+"
    r"(?P<npm>[\w@][\w@/:.-]*)"
    r"|make\s+(?:-C\s+(?P<dir>[\w./-]+)\s+)?(?P<make>[\w][\w./-]*)"
    r"|(?P<script>\./scripts/[\w./-]+))"
)
TOOLS = re.compile(
    r"(?<![\w./-])(?:npm(?!\s+run\b)|yarn|pnpm|bun|cargo|go|dotnet|gradle|mvn|just)"
    r"\s+(?:run\s+)?(test|build|dev|start|run|serve|preview)\b"
    r"|(?<![\w.-])(pytest|python3?\s+-m\s+unittest|python3?\s+[\w./-]+\.py|"
    r"node\s+[\w./-]+\.[cm]?js|docker\s+compose\s+up|uvicorn)\b"
)
TEST = re.compile(r"(?:^|[-_:/])(tests?|pytest|check|spec|e2e|unittest)(?:$|[-_:.])", re.I)
RUN = re.compile(r"(?:^|[-_:/])(build|run|dev|start|serve|preview|compile|all)(?:$|[-_:.])", re.I)


def sections(lines):
    """Yield visible lines and headings. Fenced commands count, fenced headings do not."""
    fence = None
    previous = ""
    comment = False
    for number, line in enumerate(lines, 1):
        if not fence:
            if comment:
                _, end, line = line.partition("-->")
                comment = not end
            line = re.sub(r"<!--.*?-->", "", line)
            if "<!--" in line:
                line = line.partition("<!--")[0]
                comment = True
        marker = FENCE.match(line)
        if marker:
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence) and not line[marker.end():].strip():
                fence = None
            previous = ""
            continue
        title = None
        if not fence:
            match = HEADING.match(line)
            if match:
                title = match[1]
            elif previous and re.fullmatch(r" {0,3}(?:=+|-+)\s*", line):
                yield number - 1, "", previous
        yield number, line, title
        previous = "" if title or fence else line.strip()


def lint(root):
    findings = []

    def add(line, code, message, severity="error"):
        findings.append(dict(line=line, code=code, message=message, severity=severity))

    def local(path):
        # Never follow a documentation reference outside this repository.
        resolved = (root / path).resolve()
        if resolved != root and root not in resolved.parents:
            raise ValueError("path leaves repository")
        return resolved

    @lru_cache(maxsize=128)
    def definitions(filename):
        path = local(filename)
        if not path.is_file():
            return set()
        text = path.read_text(encoding="utf-8-sig")
        if filename.name == "Makefile":
            targets = set()
            for row in text.splitlines():
                if row.startswith("\t"):
                    continue
                match = re.match(r"^ *([\w./ -]+?)\s*:(?!=)", row)
                if match:
                    targets.update(match[1].split())
            return targets
        data = json.loads(text)
        if not isinstance(data, dict) or not isinstance(data.get("scripts", {}), dict):
            raise ValueError("expected an object with an optional scripts map")
        return set(data.get("scripts", {}))

    try:
        root = root.resolve()
        doc = local("CLAUDE.md")
        if not doc.is_file():
            add(None, "missing-file", "Expected CLAUDE.md at the repository root")
            return findings
        lines = doc.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, ValueError, RuntimeError):
        add(None, "unreadable", "Cannot read CLAUDE.md as a local UTF-8 file")
        return findings

    headings = {}
    has_test = has_run = layout = False
    for number, line, title in sections(lines):
        if title:
            key = " ".join(re.sub(r"[*_\x60#]", " ", title).casefold().split())
            layout |= bool(LAYOUT.search(key))
            if key in headings:
                add(number, "duplicate-heading", f"Heading '{key}' repeats line {headings[key]}", "warning")
            headings.setdefault(key, number)
        for tool in TOOLS.finditer(line):
            action = tool[1] or tool[2]
            is_test = action in ("test", "pytest") or "unittest" in action
            has_test |= is_test
            has_run |= not is_test
        for match in COMMAND.finditer(line):
            kind = match.lastgroup
            name = match[kind].rstrip(".")
            if not name:
                continue
            if kind == "make" and name in {"sure", "a", "an", "the", "it", "this", "changes"}:
                # Ordinary prose such as "make sure" is not a Make invocation.
                if not line[:match.start()].endswith("\x60"):
                    continue
            has_test |= bool(TEST.search(name))
            has_run |= bool(RUN.search(name))
            # Handle a simple shell chain on this line, never a persistent cwd.
            cd = re.search(r"(?:^|[\s;\x60])cd\s+([\w./-]+)\s*&&\s*$", line[:match.start()])
            cwd = Path(cd[1]) if cd else Path(".")
            try:
                if kind == "script":
                    if not local(cwd / name).is_file():
                        add(number, "missing-script", f"No file at ./{(cwd / name).as_posix()}")
                else:
                    directory = match["prefix"] or match["dir"] or "."
                    filename = cwd / directory / ("package.json" if kind == "npm" else "Makefile")
                    if name not in definitions(filename):
                        add(number, f"stale-{kind}", f"'{name}' not defined in {filename.as_posix()}")
            except (OSError, ValueError, RuntimeError):
                add(number, "unreadable", f"Cannot verify '{name}': invalid file or non-local path")
    if not has_test:
        add(None, "missing-test", "Add a test command")
    if not has_run:
        add(None, "missing-run", "Add a build or run command")
    if not layout:
        add(None, "missing-layout", "Add a project layout section")
    if len(lines) > 200:
        add(201, "too-long", f"{len(lines)} lines (limit 200)", "warning")
    return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("--json", action="store_true", help="print a JSON report")
    args = parser.parse_args()
    findings = lint(args.repo)
    errors = sum(f["severity"] == "error" for f in findings)
    warnings = len(findings) - errors
    if args.json:
        print(json.dumps(dict(file="CLAUDE.md", errors=errors, warnings=warnings, findings=findings)))
    else:
        for f in findings:
            loc = "CLAUDE.md" + (f":{f['line']}" if f["line"] else "")
            print(f"{loc}: {f['severity']} [{f['code']}] {f['message']}")
        print(f"CLAUDE.md: {errors} error(s), {warnings} warning(s)")
    return int(bool(errors))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
